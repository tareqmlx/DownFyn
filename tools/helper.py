"""Disposable Phase 1 controller. No general-purpose command or URI input."""
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time

HOST = "127.0.0.1"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@contextmanager
def exclusive(profile):
    with (profile / "owner").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def owns_listener(pid, port):
    if sys.platform == "darwin":
        result = subprocess.run(
            ["/usr/sbin/lsof", "-nP", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN", "-Fn"],
            capture_output=True, text=True, timeout=2)
        return [line for line in result.stdout.splitlines() if line.startswith("n")] == [f"n{HOST}:{port}"]
    if sys.platform == "win32":
        netstat = Path(os.environ["SystemRoot"]) / "System32/netstat.exe"
        result = subprocess.run([netstat, "-ano"], capture_output=True,
                                timeout=3, creationflags=FLAGS)
        rows = [line.split() for line in result.stdout.decode("ascii", "ignore").splitlines()]
        return result.returncode == 0 and [row[1] for row in rows if len(row) == 5 and row[-1] == str(pid)
                and row[2] in ("0.0.0.0:0", "[::]:0")] == [f"{HOST}:{port}"]
    process = Path("/proc") / str(pid)
    sockets = set()
    for fd in (process / "fd").iterdir():
        try:
            sockets.add(os.readlink(fd))
        except FileNotFoundError:
            continue
    listeners = []
    for table in ("tcp", "tcp6"):
        path = process / "net" / table
        if not path.exists() and table == "tcp6":
            continue
        for line in path.read_text().splitlines()[1:]:
            row = line.split()
            if row[3] == "0A" and f"socket:[{row[9]}]" in sockets:
                listeners.append(row[1])
    return listeners == [f"0100007F:{port:04X}"]


class Refused(Exception):
    """RPC rejection. Never include the body, URL or token in an exception."""


def rpc_result(data, ident, status):
    message = json.loads(data)
    if (not isinstance(message, dict) or message.get("id") != ident or message.get("jsonrpc") != "2.0"
            or ("error" in message) == ("result" in message)):
        raise RuntimeError("unexpected RPC envelope")
    if "error" in message:
        error = message["error"]
        if not isinstance(error, dict) or type(error.get("code")) is not int:
            raise RuntimeError("unexpected RPC error")
        raise Refused()
    if status != 200:
        raise RuntimeError("unexpected RPC status")
    return message["result"]


class Child:
    def __init__(self, binary, digest, profile, ca):
        self.path = binary.resolve(strict=True)
        self.digest = digest
        self.profile = profile
        self.ca = ca
        self.serial = 0
        self.process = None
        self.token = None
        self.environment = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
        self.environment.update(HOME=str(profile), TMPDIR=str(profile), TEMP=str(profile),
                                TMP=str(profile), USERPROFILE=str(profile), LC_ALL="C")

    @staticmethod
    def choose_port():
        return 49152 + secrets.randbelow(16384)

    def start(self):
        if self.process is not None:
            raise RuntimeError("already running")
        if sha256(self.path.read_bytes()).hexdigest() != self.digest:
            raise RuntimeError("helper digest mismatch")
        version = subprocess.check_output([self.path, "--version"], cwd=self.profile,
                                          env=self.environment, creationflags=FLAGS, timeout=5)
        if b"OpenSSL/3.5.0j" not in version and b"OpenSSL/3.5.10" not in version:
            raise RuntimeError("unexpected TLS backend")
        for _ in range(3):
            self.port = self.choose_port()
            self.token = "token:" + secrets.token_hex(32)
            self.bound = threading.Event()
            try:
                self.launch()
                if not self.bound.is_set() or not self.owned():
                    self.stop(graceful=False)
                    continue
                version = self.call("getVersion")
                if (not isinstance(version, dict) or version.get("version") != "1.37.0" or
                        version.get("downfynPolicy") != "loopback-no-cookie-v1" or
                        version.get("enabledFeatures") not in (["HTTPS", "Message Digest"], ["Message Digest", "HTTPS"])):
                    raise RuntimeError("unexpected capabilities")
                info = self.call("getSessionInfo")
                self.session = info.get("sessionId") if isinstance(info, dict) else None
                if not isinstance(self.session, str) or not re.fullmatch("[0-9a-f]{40}", self.session):
                    raise RuntimeError("missing session")
                return
            except BaseException:
                self.stop(graceful=False)
                raise
        raise RuntimeError("could not verify the private IPv4 listener")

    def launch(self):
        options = f"""enable-rpc=true
rpc-listen-all=false
rpc-allow-origin-all=false
disable-ipv6=true
rpc-listen-port={self.port}
rpc-secret={self.token[6:]}
rpc-max-request-size=64K
stop-with-process={os.getpid()}
no-netrc=true
check-certificate=true
ca-certificate={self.ca}
max-tries=1
connect-timeout=5
timeout=30
allow-overwrite=false
auto-file-renaming=false
file-allocation=none
split=1
summary-interval=0
enable-color=false
console-log-level=notice
"""
        with tempfile.NamedTemporaryFile(dir=self.profile, mode="w", delete_on_close=False,
                                         encoding="utf-8", newline="\n") as stream:
            config = Path(stream.name)
            stream.write(options)
            stream.close()
            self.process = subprocess.Popen(
                [self.path, f"--conf-path={config}"], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=self.profile,
                env=self.environment, creationflags=FLAGS)
            self.reader = threading.Thread(target=self.drain, daemon=True)
            self.reader.start()
            deadline = time.monotonic() + 4
            while not self.bound.wait(0.05) and self.process.poll() is None and time.monotonic() < deadline:
                pass

    def drain(self):
        expected = f"IPv4 RPC: listening on TCP port {self.port}".encode()
        with self.process.stdout as stream:
            while line := stream.readline(4096):
                if line.rstrip().endswith(expected):
                    self.bound.set()
                # Drop everything else, including request paths and error text.

    def owned(self):
        return self.process is not None and self.process.poll() is None and owns_listener(
            self.process.pid, self.port) and self.process.poll() is None

    def call(self, method, *args, auth=True):
        self.serial += 1
        ident = str(self.serial)
        params = ([self.token] if auth is True else ["token:wrong"] if auth else []) + list(args)
        body = json.dumps(dict(jsonrpc="2.0", id=ident, method="aria2." + method, params=params))
        if len(body) > 65536:
            raise ValueError("oversize RPC")
        # Connect without a proxy, then verify again before sending any data.
        conn = HTTPConnection(HOST, self.port, timeout=3)
        try:
            conn.connect()
            if not self.owned():
                raise RuntimeError("lost child ownership")
            conn.request("POST", "/jsonrpc", body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            data = response.read(65537)
            if len(data) > 65536 or response.status not in (200, 400, 404, 500):
                raise RuntimeError("invalid RPC transport")
            return rpc_result(data, ident, response.status)
        finally:
            conn.close()

    def stop(self, graceful=True, *, interrupt_fixture=False):
        child = self.process
        if child is None:
            self.token = None
            return
        clean = False
        try:
            if graceful and child.poll() is None:
                # aria2 retains the most recent error across successful retries.
                # Only accept a transfer error reported by this owned process.
                stats = self.call("getGlobalStat")
                expected = {0}
                if interrupt_fixture and stats["numActive"] != "0":
                    # A controlled test holds the response open to exercise exit 7.
                    expected.add(7)
                elif stats["numActive"] != "0":
                    # A failure can race a close. Freeze active work before
                    # reading the stopped results that determine the exit code.
                    if self.call("pauseAll") != "OK":
                        raise RuntimeError("helper did not acknowledge pause")
                    deadline = time.monotonic() + 5
                    while (stats := self.call("getGlobalStat"))["numActive"] != "0":
                        if time.monotonic() >= deadline:
                            raise TimeoutError("helper still active at shutdown")
                        time.sleep(0.05)
                if stats["numStopped"] != "0":
                    results = self.call("tellStopped", 0, 1000, ["status", "errorCode"])
                    for result in reversed(results):
                        if result["status"] == "error":
                            expected.add(int(result["errorCode"]))
                            break
                acknowledged = self.call("shutdown") == "OK"
                clean = child.wait(timeout=7) in expected and acknowledged
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=4)
            self.reader.join(timeout=2)
            self.process = None
            self.token = None
        if graceful and not clean:
            raise RuntimeError("unclean helper shutdown")

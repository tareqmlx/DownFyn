"""Run from a staged Downfyn proof directory, with Python 3.13+."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import os
import secrets
import select
import subprocess
import sys
import tempfile
import threading
import time

from fixtures import Origins, DIGEST, PAYLOAD
from helper import Child, Refused, exclusive, FLAGS

ROOT = Path(__file__).resolve().parent
EXT = ".exe" if os.name == "nt" else ""
GID = "000000000000000a"


def binary(name):
    if name == "Downfyn" and sys.platform == "darwin":
        return ROOT / "Downfyn.app/Contents/MacOS/Downfyn"
    return ROOT / (name + EXT)


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def verify(path):
    require(sha256(path.read_bytes()).hexdigest() == DIGEST, "payload mismatch")


def publish(path, destination):
    # Hard-link creation is atomic and refuses an occupied name. Both names
    # are on one local filesystem in the private test directory.
    os.link(path, destination, follow_symlinks=False)
    path.unlink()


def store_test(directory):
    program = binary("store")
    result = subprocess.run([program], cwd=directory, capture_output=True, timeout=10)
    require(result.returncode == 0 and result.stdout.strip() == b"committed", "initial commit failed")
    for _ in range(2):
        with subprocess.Popen([program], cwd=directory, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, creationflags=FLAGS) as writer:
            timeout = threading.Timer(10, writer.kill)
            timeout.start()
            try:
                line = writer.stdout.readline()
                require(line.strip() == b"in-transaction", "reopen or WAL recovery failed")
            finally:
                writer.kill()
                writer.wait(timeout=4)
                timeout.cancel()
    # Reopen once more and let the last transaction commit normally.
    result = subprocess.run([program], cwd=directory, input=b"x", capture_output=True, timeout=10)
    require(result.returncode == 0 and result.stdout.strip() == b"in-transaction", "recovered commit failed")
    print("PASS Blood SQLite FULL sync, reopen, two interrupted writes and recovery")


class Controller:
    def __init__(self, directory, origins):
        self.directory = directory
        self.origins = origins
        self.gid = GID
        self.session = None
        digest = json.loads((ROOT / "checksums.json").read_text())["aria2c" + EXT]
        self.child = Child(binary("aria2c"), digest, directory, origins.ca)

    def restart(self):
        self.child.stop()
        self.child.start()
        require(self.child.session != self.session, "session not rotated")
        self.session = self.child.session
        self.origins.release.set()

    def add(self, url, gid=GID):
        self.gid = gid
        stage = Path(tempfile.mkdtemp(dir=self.directory))
        self.file = stage / "fixture.bin"
        returned = self.child.call("addUri", [url], {
            "gid": gid, "pause": "true", "dir": str(stage), "out": self.file.name,
        })
        require(returned == gid, "GID mismatch")
        status = self.wait_for("paused")
        require(Path(status["files"][0]["path"]) == self.file, "staging path mismatch")
        return 101

    def status(self):
        status = self.child.call("tellStatus", self.gid, [
            "gid", "status", "completedLength", "totalLength", "files", "errorCode"])
        require(status["gid"] == self.gid, "wrong job")
        return status

    def wait_for(self, *states):
        until = time.monotonic() + 15
        while time.monotonic() < until:
            status = self.status()
            if status["status"] in states:
                return status
            require(status["status"] != "error", "transfer error " + status.get("errorCode", "?"))
            time.sleep(0.06)
        raise TimeoutError("expected " + str(states))

    def progress(self):
        status = self.status()
        state = status["status"]
        if state == "complete":
            verify(self.file)
            return 100
        if state == "active":
            return min(99, int(status["completedLength"]) * 100 // len(PAYLOAD))
        return {"paused": 101, "removed": 102, "waiting": 103, "error": 104}[state]

    def dispatch(self, op):
        if op == 1:
            return self.add(self.origins.https + "/slow")
        if op == 2:
            return self.progress()
        if op == 3:
            self.child.call("pause", self.gid)
            self.wait_for("paused", "complete")
            return self.progress()
        if op == 4:
            self.child.call("unpause", self.gid)
            self.wait_for("active", "complete")
            return self.progress()
        if op == 5:
            try:
                self.child.call("remove", self.gid)
            except Refused:
                require(self.status()["status"] == "complete", "unexpected cancellation failure")
            self.wait_for("complete", "removed")
            return self.progress()
        if op == 6:
            self.child.stop()
            return 106
        if op == 7:
            self.restart()
            return 107
        if op == 8:
            self.wait_for("complete")
            return self.progress()
        if op == 9:
            self.origins.log.clear()
            if self.child.process is None:
                self.restart()
            self.origins.release.set()
            self.add(self.origins.https + "/slow", secrets.token_hex(8))
            return self.dispatch(4)
        if op == 10:
            self.child.stop(graceful=False)
            return 104
        if op == 11:
            if self.origins.release.is_set():
                self.origins.release.clear()
                return 110
            self.origins.release.set()
            return 111
        raise ValueError("unknown operation")

    def drive(self, mode):
        gui = mode != "contract"
        command = [binary("Downfyn" if gui else "probe")]
        if mode == "smoke":
            command.append("--smoke")
        with subprocess.Popen(command, cwd=self.directory, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, creationflags=FLAGS) as client:
            timeout = threading.Timer(90, client.kill) if mode != "window" else None
            if timeout:
                timeout.start()
            try:
                while data := client.stdout.read(1):
                    try:
                        value = self.dispatch(data[0])
                    except (OSError, Refused, RuntimeError):
                        if mode != "window":
                            raise
                        self.child.stop(graceful=False)
                        value = 104
                    if data[0] != 2:
                        print("  command", data[0], "response", value, flush=True)
                    client.stdin.write(bytes([value]))
                    client.stdin.flush()
                code = client.wait(timeout=5)
                require(code == 0, f"{mode} proof exited {code}")
            finally:
                if timeout:
                    timeout.cancel()
                if client.poll() is None:
                    client.kill()
        print("PASS", mode)

    def transport_tests(self):
        for auth in (False, "wrong"):
            try:
                self.child.call("getGlobalStat", auth=auth)
            except Refused:
                continue
            raise RuntimeError("unauthorized RPC succeeded")
        print("PASS IPv4 ownership, authenticated handshake, missing and incorrect tokens")
        f = self.origins
        for scheme, path, expected in [
            ("http", "/relative", ["http/relative", "http/file"]),
            ("https", "/same", ["https/same", "https/file"]),
            ("http", "/upgrade", ["http/upgrade", "https/same", "https/file"]),
            ("https", "/downgrade", ["https/downgrade"]),
            ("http", "/chain", ["http/chain", "https/downgrade"]),
            ("http", "/chain-ftp", ["http/chain-ftp", "https/ftp"]),
            ("https", "/credentials", ["https/credentials"]),
            ("https", "/unknown", ["https/unknown"]),
            ("https", "/no-range", ["https/no-range"]),
            ("https", "/empty", ["https/empty"]),
            ("https", "/interrupt", ["https/interrupt"]),
        ]:
            f.log.clear()
            self.add(getattr(f, scheme) + path, secrets.token_hex(8))
            self.child.call("unpause", self.gid)
            result = self.wait_for("complete", "error")
            state = result["status"]
            if state == "error":
                self.child.expected_exit = int(result["errorCode"])
            received = [s + p for s, p, _ in f.log]
            require(not select.select([f.trap], [], [], 0)[0], "forbidden FTP connection")
            require(received == expected, f"unexpected requests {received}")
            rejected = path in ("/downgrade", "/chain", "/chain-ftp", "/credentials", "/interrupt")
            require(state == ("error" if rejected else "complete"), "wrong outcome " + path)
            if path == "/empty":
                require(self.file.read_bytes() == b"", "nonempty")
            elif not rejected:
                verify(self.file)
            print("PASS", state, " -> ".join(received))
        self.child.ca = f.wrong
        self.restart()
        f.log.clear()
        self.add(f.https + "/file")
        self.child.call("unpause", self.gid)
        require(self.wait_for("complete", "error")["status"] == "error" and not f.log,
                "untrusted certificate accepted")
        self.child.expected_exit = int(self.status()["errorCode"])
        print("PASS unrelated certificate rejected before HTTP")
        self.child.ca = f.ca
        self.restart()

    def publish_test(self):
        dest = self.directory / "final.bin"
        dest.write_bytes(b"untouched")
        try:
            publish(self.file, dest)
        except FileExistsError:
            require(dest.read_bytes() == b"untouched", "destination changed")
        else:
            raise RuntimeError("overwrote existing file")
        verify(self.file)
        fresh = self.directory / "fresh.bin"
        publish(self.file, fresh)
        verify(fresh)
        require(not self.file.exists(), "staging name still present")
        print("PASS no-replace publication", DIGEST)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("test", "smoke", "window", "contract", "uitest"))
    mode = parser.parse_args().mode
    if sys.version_info < (3, 13):
        raise SystemExit("Use Python 3.13+ for private Windows test directories")
    if sys.platform == "linux" and mode in ("window", "smoke"):
        gpu = ROOT / "libwgpu_native.so"
        if not gpu.is_file():
            raise SystemExit("Renderer missing. Restore libwgpu_native.so from the Downfyn package and install a Vulkan driver.")
        os.environ["LD_LIBRARY_PATH"] = str(ROOT)
    with tempfile.TemporaryDirectory(prefix="Downfyn 測試 ") as folder:
        directory = Path(folder)
        if mode == "test":
            store_test(directory)
        if os.name != "nt":
            require(directory.stat().st_mode & 0o077 == 0, "insecure test profile")
        with exclusive(directory), Origins(directory, binary("openssl")) as origins:
            controller = Controller(directory, origins)
            controller.restart()
            try:
                if mode == "test":
                    controller.transport_tests()
                    controller.drive("contract")
                else:
                    controller.drive(mode)
                if mode in ("smoke", "uitest"):
                    require(any(h and h.startswith("bytes=") and not h.startswith("bytes=0-")
                                for _, _, h in origins.log), "resume used no range")
                    controller.publish_test()
            finally:
                controller.child.stop()
            print("PASS owned helper reaped")


if __name__ == "__main__":
    main()

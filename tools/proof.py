"""Run from a staged Downfyn proof directory, with Python 3.13+."""
from contextlib import nullcontext
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
import argparse
import json
import os
import re
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time

from fixtures import Origins, DIGEST, PAYLOAD, certificate
from helper import Child, Refused, exclusive, owns_listener, FLAGS, HOST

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


def certificate_test(directory):
    from unittest.mock import patch

    with tempfile.TemporaryDirectory(dir=directory) as profile:
        root = Path(profile)
        ambient = root / "ambient.cnf"
        ambient.write_text("[invalid")
        with patch.dict(os.environ, OPENSSL_CONF=str(ambient)), patch.object(
                subprocess, "run", wraps=subprocess.run) as run:
            key, cert = certificate(root, binary("openssl"), "private")
        options = run.call_args.kwargs
        require(options["cwd"] == root and options["env"]["OPENSSL_CONF"] == "certificate.cnf",
                "OpenSSL did not use its private configuration")
        require(key.is_file() and cert.is_file(), "certificate generation failed")
    print("PASS certificate generation ignores ambient OpenSSL configuration")


def store_test(directory):
    program = binary("store")
    result = subprocess.run([program], cwd=directory, capture_output=True, timeout=10)
    require(result.returncode == 0 and result.stdout.strip() == b"committed", "initial commit failed")
    for after_commit in (False, False, True):
        with subprocess.Popen([program], cwd=directory, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, creationflags=FLAGS) as writer:
            timeout = threading.Timer(10, writer.kill)
            timeout.start()
            try:
                line = writer.stdout.readline()
                require(line.strip() == b"in-transaction", "reopen or WAL recovery failed")
                if after_commit:
                    writer.stdin.write(b"x")
                    writer.stdin.flush()
                    require(writer.stdout.readline().strip() == b"committed-second", "commit failed")
                    require((directory / "probe.db-wal").stat().st_size > 32, "missing WAL frames")
                require(writer.poll() is None, "writer exited before interruption")
            finally:
                writer.kill()
                writer.wait(timeout=4)
                timeout.cancel()
    result = subprocess.run([program], cwd=directory, input=b"", capture_output=True, timeout=10)
    require(result.returncode == 0 and result.stdout.strip() == b"recovered", "lost committed rows")
    print("PASS SQLite WAL and FULL sync, two interrupted writes and recovery after committed crash")


class Controller:
    def __init__(self, directory, origins):
        self.directory = directory
        self.origins = origins
        self.gid = GID
        self.session = None
        self.paused_removal = None
        digest = json.loads((ROOT / "checksums.json").read_text())["aria2c" + EXT]
        self.child = Child(binary("aria2c"), digest, directory, origins.ca)

    def restart(self):
        self.child.stop()
        self.child.start()
        require(self.child.session != self.session, "session not rotated")
        self.session = self.child.session
        self.paused_removal = None
        self.origins.release.set()

    def add(self, url, gid=GID):
        self.paused_removal = None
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
        require(isinstance(status, dict) and status.get("gid") == self.gid, "wrong job")
        require(status.get("status") in ("active", "waiting", "paused", "removed", "complete", "error"),
                "unknown transfer state")
        for name in ("completedLength", "totalLength"):
            value = status.get(name)
            require(isinstance(value, str) and re.fullmatch("[0-9]{1,20}", value) and int(value) <= len(PAYLOAD),
                    "invalid fixture length")
        if status["status"] == "paused":
            files = status.get("files")
            require(isinstance(files, list) and len(files) == 1 and isinstance(files[0], dict)
                    and isinstance(files[0].get("path"), str), "missing fixture path")
        return status

    def wait_for(self, *states):
        until = time.monotonic() + 15
        while time.monotonic() < until:
            status = self.status()
            if status["status"] in states:
                return status
            require(status["status"] != "error", "transfer failed")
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
        # A lost Cancel reply can be reconciled only from a confirmed removal.
        # aria2 has no tellStatus record for a removed paused group.
        if op in (2, 5) and self.paused_removal == (self.session, self.gid):
            require(self.child.call("getSessionInfo")["sessionId"] == self.session,
                    "session changed after paused removal")
            return 102
        if op == 2:
            return self.progress()
        if op in (3, 5):
            method, expected = ("pause", "paused") if op == 3 else ("remove", "removed")
            paused = op == 5 and self.status()["status"] == "paused"
            if paused:
                before = self.child.call("getGlobalStat")
            try:
                require(self.child.call(method, self.gid) == self.gid, "unexpected mutation GID")
            except Refused:
                require(self.status()["status"] == "complete", "unexpected mutation refusal")
            else:
                if paused:
                    # aria2 erases a paused (reserved) group immediately.
                    # This single-job fixture must now have an empty queue,
                    # with no new stopped result, in the same session.
                    after = self.child.call("getGlobalStat")
                    require(before["numWaiting"] == "1" and after["numWaiting"] == "0"
                            and after["numActive"] == "0" and before["numStoppedTotal"] == after["numStoppedTotal"]
                            and self.child.call("getSessionInfo")["sessionId"] == self.session,
                            "paused removal was not confirmed")
                    self.paused_removal = (self.session, self.gid)
                    return 102
            self.wait_for(expected, "complete")
            return self.progress()
        if op == 4:
            self.child.call("unpause", self.gid)
            self.wait_for("active", "complete")
            return self.progress()
        if op == 6:
            self.child.stop()
            return 106
        if op == 7:
            self.restart()
            return 107
        if op == 8:
            self.origins.release.set()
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

    def respond(self, op, mode):
        try:
            return self.dispatch(op)
        except (OSError, Refused, RuntimeError, subprocess.SubprocessError, HTTPException,
                json.JSONDecodeError, UnicodeDecodeError):
            if mode != "window":
                raise
            self.child.stop(graceful=False)
            return 104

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
                    if data[0] == 1:
                        require(mode == "contract", "unexpected fixture add")
                        gid = client.stdout.read(16)
                        require(re.fullmatch(b"[0-9a-f]{16}", gid) and gid != b"0" * 16, "invalid fixture GID")
                        # Keep the transfer active until the test signals completion.
                        self.origins.release.clear()
                        value = self.add(self.origins.https + "/slow", gid.decode("ascii"))
                    else:
                        value = self.respond(data[0], mode)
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

    def ownership_test(self):
        port = self.child.port
        require(not owns_listener(self.child.process.pid, port ^ 1), "accepted wrong port")
        require(not owns_listener(os.getpid(), port), "accepted wrong listener owner")
        # Point one RPC at our own listener. The TCP connection may open, but
        # no request bytes (in particular the token) may reach the wrong owner.
        with socket.create_server((HOST, 0)) as listener:
            listener.settimeout(2)
            self.child.port = listener.getsockname()[1]
            try:
                self.child.call("getGlobalStat")
            except RuntimeError as error:
                require(str(error) == "lost child ownership", "unexpected ownership failure")
            else:
                raise RuntimeError("sent RPC to an unrelated listener")
            finally:
                self.child.port = port
            with listener.accept()[0] as peer:
                peer.settimeout(2)
                require(peer.recv(1) == b"", "sent bytes before verifying ownership")
        print("PASS wrong port and owner rejected before transmitting RPC data")

        # Exercise the actual bind failure. The pre-existing listener must
        # receive no traffic, even during the authenticated startup handshake.
        from unittest.mock import patch
        self.child.stop()
        with socket.socket() as occupied:
            if os.name == "nt":
                occupied.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            occupied.bind((HOST, 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            with patch.object(self.child, "choose_port", side_effect=[port, self.child.choose_port(),
                                                                     self.child.choose_port()]):
                self.restart()
            require(self.child.port != port and self.child.owned(), "did not replace occupied listener")
            require(not select.select([occupied], [], [], 0)[0], "connected to occupied listener")
        print("PASS private listener collision recovered on a fresh port")

    def interruption_tests(self):
        # Hold the fixture open after its first chunk so completion cannot win.
        self.origins.release.clear()
        try:
            self.add(self.origins.https + "/slow", secrets.token_hex(8))
            require(self.dispatch(4) < 100, "expected active transfer before cancellation")
            require(self.dispatch(5) == 102, "active cancellation did not confirm removal")
            print("PASS active cancellation confirmed removed")
            self.add(self.origins.https + "/slow", secrets.token_hex(8))
            require(self.dispatch(4) < 100, "expected active transfer before shutdown")
            process = self.child.process
            self.child.stop(interrupt_fixture=True)
            require(process.returncode == 7 and self.child.process is None and self.child.token is None,
                    "active shutdown did not reap the interrupted transfer")
            print("PASS graceful active shutdown with exit 7")
        finally:
            self.origins.release.set()
        self.restart()
        self.origins.release.clear()
        try:
            self.add(self.origins.https + "/slow")
            require(self.dispatch(4) < 100, "expected active transfer at close")
            self.child.stop()
            print("PASS graceful close settles active transfer before checking errors")
        finally:
            self.origins.release.set()
        self.restart()

    def recovery_tests(self):
        from http.client import IncompleteRead
        from unittest.mock import patch

        # This is a real crash outside the intentional Stop helper path.
        previous = self.session
        self.origins.release.clear()
        try:
            self.add(self.origins.https + "/slow")
            require(self.dispatch(4) < 100, "expected active transfer before crash")
            self.child.process.kill()
            self.child.process.wait(timeout=4)
            require(self.respond(2, "window") == 104 and self.child.process is None,
                    "crash did not leave a retryable state")
        finally:
            self.origins.release.set()
        require(self.respond(9, "window") < 100 and self.session != previous,
                "retry did not rotate the helper")
        require(self.respond(8, "window") == 100, "retry did not finish")
        with patch.object(self.child, "owned", side_effect=subprocess.TimeoutExpired("owner check", 2)):
            require(self.respond(2, "window") == 104 and self.child.process is None,
                    "command timeout did not leave a retryable state")
        print("PASS window crash recovery, retry to completion and ownership timeout")

        for error in (IncompleteRead(b""), json.JSONDecodeError("invalid", "", 0),
                      UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")):
            self.restart()
            with patch.object(self.child, "call", side_effect=error):
                require(self.respond(2, "window") == 104 and self.child.process is None,
                        "malformed reply did not leave a retryable state")
        require(self.respond(9, "window") < 100 and self.respond(8, "window") == 100,
                "retry after malformed reply failed")
        print("PASS truncated, malformed JSON and non-UTF-8 response recovery")

        for retry in (False, True):
            self.restart()
            self.add(self.origins.https + "/interrupt")
            self.child.call("unpause", self.gid)
            self.wait_for("error")
            require(self.respond(2, "window") == 104, "missed failed transfer")
            if retry:
                require(self.respond(9, "window") < 100 and self.respond(8, "window") == 100,
                        "retry after a transfer error failed")
            self.child.stop()
        print("PASS shutdown after a transfer error with and without successful retry")
        self.restart()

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
            # Scope the TCP trap to the only redirect that advertises its port.
            # An FTP client can connect without sending a single command.
            with (socket.create_server((HOST, 0)) if path == "/chain-ftp" else nullcontext()) as trap:
                if trap:
                    f.redirects["/ftp"] = f"ftp://{HOST}:{trap.getsockname()[1]}/denied"
                try:
                    self.child.call("unpause", self.gid)
                    result = self.wait_for("complete", "error")
                    if trap:
                        require(not select.select([trap], [], [], 0)[0], "forbidden FTP connection")
                finally:
                    if trap:
                        del f.redirects["/ftp"]
            state = result["status"]
            received = [s + p for s, p, _ in f.log]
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
            certificate_test(directory)
        if os.name != "nt":
            require(directory.stat().st_mode & 0o077 == 0, "insecure test profile")
        with exclusive(directory), Origins(directory, binary("openssl")) as origins:
            controller = Controller(directory, origins)
            controller.restart()
            try:
                if mode == "test":
                    controller.ownership_test()
                    controller.interruption_tests()
                    controller.recovery_tests()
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

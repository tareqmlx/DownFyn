"""Loopback-only test origins. No machine trust settings or real URLs."""
from contextlib import ExitStack
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import socketserver
import re
import socket
import ssl
import subprocess
import threading
import time

LARGE_SIZE = (1 << 32) + 37
PAYLOAD = bytes(range(256)) * 8192
DIGEST = "91d3beb88a9b2f778a6c44a1c53b63d3c79931845a9aef84b3fb414610bd1938"
if sha256(PAYLOAD).hexdigest() != DIGEST:
    raise RuntimeError("changed fixture")


def certificate(directory, openssl, name):
    key, cert = directory / (name + ".key"), directory / (name + ".pem")
    config = directory / "certificate.cnf"
    config.write_text("""[req]
distinguished_name=dn
prompt=no
x509_extensions=server
[dn]
CN=localhost
[server]
subjectAltName=IP:127.0.0.1
basicConstraints=critical,CA:FALSE
extendedKeyUsage=serverAuth
""")
    # The CLI reads its default config before processing req's -config flag.
    # Use the private profile for both lookups, including on non-ASCII paths.
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    env.update(OPENSSL_CONF=config.name, HOME=str(directory), TEMP=str(directory),
               TMP=str(directory), TMPDIR=str(directory))
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-days", "2", "-config", config.name, "-keyout", key.name, "-out", cert.name],
                   cwd=directory, env=env, timeout=20, check=True, stderr=subprocess.DEVNULL,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return key, cert


class LoopbackServer(ThreadingHTTPServer):
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        try:
            self.respond()
        except (OSError, ssl.SSLError):
            pass  # Pausing and cancellation close the transfer socket.

    protocol_version = "HTTP/1.1"

    def respond(self):
        self.close_connection = True
        f = self.server.fixture
        path = self.path
        header = self.headers.get("Range")
        f.log.append((self.server.scheme, path, header))
        if path == "/private" and f.auth_target:
            f.authorized = self.headers.get("Authorization") == "Bearer fixture-only"
            if not f.authorized:
                self.send_error(401)
                return
            self.send_response(302)
            self.send_header("Location", f.auth_target + "/public")
            self.send_header("Set-Cookie", "fixture=marker; Path=/; Secure")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.headers.get("Authorization") or self.headers.get("Cookie"):
            f.leaked = True
            self.send_error(403)
            return
        if path == "/large" and f.large:
            self.send_response(200)
            self.send_header("Content-Length", str(LARGE_SIZE))
            self.end_headers()
            for offset in range(0, LARGE_SIZE, len(PAYLOAD)):
                self.wfile.write(PAYLOAD[:LARGE_SIZE - offset])
            return
        if path in f.redirects:
            self.send_response(302)
            self.send_header("Connection", "close")
            self.send_header("Location", f.redirects[path])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if re.fullmatch(r"/slow-[0-9]", path):
            path = "/slow"
        if path == "/hold" and f.replace_on_retry and sum(p == "/hold" for _, p, _ in f.log) > 1:
            path = "/file"
            f.payload = PAYLOAD[::-1]
        if path not in ("/file", "/slow", "/stall", "/hold", "/unknown", "/empty",
                        "/no-range", "/interrupt", "/denied", "/public"):
            self.send_error(404)
            return
        data = b"" if path == "/empty" else f.payload
        start, end = 0, len(data) - 1
        ranged = header and path != "/no-range" and f.ranges
        if ranged:
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", header)
            if not match:
                self.send_error(416)
                return
            start = int(match[1])
            if match[2]:
                end = min(end, int(match[2]))
            if start > end:
                self.send_error(416)
                return
        self.send_response(206 if ranged else 200)
        self.send_header("Connection", "close")
        if ranged:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        if path != "/no-range":
            self.send_header("Accept-Ranges", "bytes")
        if path != "/unknown":
            self.send_header("Content-Length", str(end - start + 1))
        else:
            self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for offset in range(start, end + 1, 16384):
            if offset > start:
                if path == "/interrupt":
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                if path == "/slow":
                    if not f.release.wait(25):
                        return
                    time.sleep(0.045)
                if path == "/hold":
                    if not f.hold.wait(25):
                        return
                if path == "/stall" and not f.release.wait(25):
                    return
            chunk = data[offset:min(offset + 16384, end + 1)]
            if path == "/unknown":
                self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
            else:
                self.wfile.write(chunk)
        if path == "/unknown":
            self.wfile.write(b"0\r\n\r\n")


class Origins(ExitStack):
    def __init__(self, directory: Path, openssl, *, https_only=False, auth=False, large=False):
        super().__init__()
        self.log = []
        self.authorized = self.leaked = False
        self.large = large
        self.replace_on_retry = False
        self.ranges = True
        self.payload = PAYLOAD
        self.release = threading.Event()
        self.hold = threading.Event()
        key, self.ca = certificate(directory, openssl, "fixture")
        _, self.wrong = certificate(directory, openssl, "unrelated")
        with ExitStack() as cleanup:
            self.http = None if https_only else self.start(cleanup, "http")
            self.https = self.start(cleanup, "https", key)
            self.auth_target = self.start(cleanup, "https", key) if auth else None
            self.redirects = {} if https_only else {
                "/relative": "/file",
                "/same": self.https + "/file",
                "/upgrade": self.https + "/same",
                "/downgrade": self.http + "/denied",
                "/chain": self.https + "/downgrade",
                "/chain-ftp": self.https + "/ftp",
                "/credentials": self.https.replace("//", "//user:pass@") + "/denied",
            }
            self.callback(cleanup.pop_all().close)
            self.callback(self.release.set)
            self.callback(self.hold.set)

    def start(self, cleanup, scheme, key=None):
        server = LoopbackServer(("127.0.0.1", 0), Handler)
        cleanup.callback(server.server_close)
        server.fixture = self
        server.scheme = scheme
        if key:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(self.ca, key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        cleanup.callback(server.shutdown)
        return f"{scheme}://127.0.0.1:{server.server_port}"

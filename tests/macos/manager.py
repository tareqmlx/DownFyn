"""XCUITest fixture for the self-contained app. All writes use a disposable home."""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import json
import os
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools import build
from tools.fixtures import Origins, DIGEST


class Manager(ExitStack):
    def __init__(self, workflow):
        super().__init__()
        home = Path(self.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.home = home
        self.workflow = workflow
        self.folder = home / "Downloads"
        if workflow == "testBatch":
            self.folder = home / "Downfyn Batch"
        self.folder.mkdir()
        project = build.ROOT / ".local/automation"
        contents = project / "Manager.app/Contents"
        mac = contents / "MacOS"
        mac.mkdir(exist_ok=True, parents=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleName": "Downfyn", "CFBundleExecutable": "Downfyn",
            "CFBundleIdentifier": "org.downfyn.internal.tests", "CFBundlePackageType": "APPL",
            "CFBundleVersion": "1", "NSHighResolutionCapable": True,
        }))
        engine = build.engine_dir((build.BUILD / "engine-dir").read_text().strip())
        build.engine_receipt(engine, "package")
        self.origins = self.enter_context(Origins(home, engine / "ssl/bin/openssl", https_only=True))
        self.origins.release.set()
        shutil.copy2(build.BUILD / "manager", mac / "Downfyn")
        shutil.copy2(engine / "aria2-1.37.0/src/aria2c", mac)
        resources = contents / "Resources"
        resources.mkdir(exist_ok=True)
        shutil.copy2(self.origins.ca, resources / "roots.crt")
        (resources / "runtime.sha256").write_text(build.digest(mac / "aria2c") + build.digest(resources / "roots.crt"))
        (project / "origin.txt").write_text(self.origins.https)
        if workflow == "testBatch":
            (project / "folder.txt").write_text(str(self.folder))
            self.callback((project / "folder.txt").unlink, missing_ok=True)
        self.process = subprocess.Popen([mac / "Downfyn"], env=dict(os.environ, HOME=str(home)))
        self.callback(self.stop)

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)

    def verify(self):
        if self.process.wait(timeout=16):
            raise RuntimeError("Manager did not exit cleanly")
        payload = self.folder / "download-1.bin"
        if sha256(payload.read_bytes()).hexdigest() != DIGEST:
            raise RuntimeError("Published bytes changed")
        if not subprocess.check_output(["/usr/bin/xattr", "-p", "com.apple.quarantine", payload]).startswith(b"0081;"):
            raise RuntimeError("Missing quarantine")
        if self.workflow == "testBatch" and ((self.folder / "download-2.bin").exists() or
                           any(self.folder.glob(".downfyn-*/payload*")) or
                           sorted(p for _, p, _ in self.origins.log) != ["/file", "/hold"]):
            counts = {key: sum(p == key for _, p, _ in self.origins.log)
                      for key in ("/file", "/hold")}
            partials = [p.name for p in self.folder.glob(".downfyn-*/payload*")]
            published = (self.folder / "download-2.bin").exists()
            raise RuntimeError(f"Batch requests {counts} of {len(self.origins.log)}, partials {partials}, published second {published}")
        if self.workflow == "testIntegrity" and [p for _, p, _ in self.origins.log] != ["/interrupt", "/file"]:
            raise RuntimeError("Missing mirror fallback")
        if (self.folder / "second.bin").exists() or any(path == "/empty" for _, path, _ in self.origins.log):
            raise RuntimeError("Cancelled paused download was started")
        profile = self.home / "Library/Application Support/Downfyn"
        if (profile / "launch.conf").exists() or (profile / "running").exists():
            raise RuntimeError("Unclean shutdown")
        if self.workflow == "testManager":
            with sqlite3.connect((profile / "queue.db").as_uri() + "?mode=ro", uri=True) as db:
                saved = json.loads(db.execute("SELECT payload FROM queue WHERE id=1").fetchone()[0])
                if saved["limits"]["speed"] != 4096:
                    raise RuntimeError("Bandwidth setting did not persist")
        for file in profile.glob("queue.db*"):
            data = file.read_bytes()
            if self.origins.https.encode() in data or b"token:" in data:
                raise RuntimeError("Sensitive material in profile")
        print("PASS native manager, SHA-256, quarantine, private history and shutdown", flush=True)

"""Upgrade between two verified internal DMGs without touching /Applications."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time

from tools import build, desktop


class Upgrade(ExitStack):
    def __init__(self):
        super().__init__()
        self.marker = build.ROOT / ".local/automation/upgrade-path.txt"
        self.marker.unlink(missing_ok=True)
        self.app = None
        self.check = None
        images = [build.OUT / f"Downfyn-{version}-{build.TARGET}.dmg"
                  for version in ("0.5.0", desktop.VERSION)]
        if not all(image.is_file() for image in images):
            return
        self.home = Path(self.enter_context(tempfile.TemporaryDirectory())).resolve()
        (self.home / "Downloads").mkdir()
        for i, image in enumerate(images):
            build.verify(image, json.loads(image.with_suffix(".json").read_text())["sha256"])
            mount = self.home / "mount"
            subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image],
                           check=True, stdout=subprocess.DEVNULL)
            try:
                app = self.home / f"Version{i}.app"
                subprocess.run(["ditto", mount / "Downfyn.app", app], check=True)
                subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
            finally:
                subprocess.run(["hdiutil", "detach", mount], stdout=subprocess.DEVNULL, check=True)
        self.app = self.home / "Downfyn.app"
        self.marker.write_text(str(self.app))
        self.callback(self.marker.unlink, missing_ok=True)

    def start(self):
        executor = self.enter_context(ThreadPoolExecutor(max_workers=1))
        self.check = executor.submit(self.exercise)

    def exercise(self):
        if not self.app:
            return
        for i in range(2):
            (self.home / f"Version{i}.app").rename(self.app)
            (self.home / f"installed{i}").touch()
            with subprocess.Popen([self.app / "Contents/MacOS/Downfyn"],
                                  env=dict(os.environ, HOME=str(self.home))) as process:
                try:
                    if process.wait(timeout=55):
                        raise RuntimeError("Installed app failed")
                finally:
                    if process.poll() is None:
                        process.terminate()
            profile = self.home / "Library/Application Support/Downfyn"
            if not (profile / "queue.db").is_file() or (profile / "running").exists():
                raise RuntimeError("Installed app lost profile or helper")
            self.app.rename(self.home / f"Tested{i}.app")
            if not i:
                time.sleep(2)
        print("PASS isolated DMG installation and queue upgrade", flush=True)

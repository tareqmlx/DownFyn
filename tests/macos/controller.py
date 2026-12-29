"""Keep the fixture server outside the UI runner's sandbox."""
from pathlib import Path
import plistlib
import select
import shutil
import subprocess
import sys
import time
from manager import Manager
from upgrade import Upgrade

root = Path(".local/Downfyn Proof 測試")
selected = sys.argv[-1].split("/")[-1]


def stage_checklist():
    # XCUITest needs an application URL for the unmodified upstream example.
    contents = Path(".local/automation/Checklist.app/Contents")
    (contents / "MacOS").mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "checklist", contents / "MacOS")
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "Checklist", "CFBundleExecutable": "checklist",
        "CFBundleIdentifier": "org.downfyn.proof.checklist", "CFBundlePackageType": "APPL",
        "CFBundleVersion": "1", "NSHighResolutionCapable": True,
    }))


def pending_close():
    program = root / "Downfyn.app/Contents/MacOS/Downfyn"
    with subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as client:
        try:
            if not select.select([client.stdout], [], [], 20)[0] or client.stdout.read(1) != bytes([9]):
                raise RuntimeError("Expected a pending Add request")
            time.sleep(6)
            client.stdin.write(bytes([104]))
            client.stdin.flush()
            if client.wait(timeout=8) != 0:
                raise RuntimeError("Pending client did not exit cleanly")
        finally:
            if client.poll() is None:
                client.kill()
    print("PASS delayed reply delivered and window process reaped", flush=True)


stage_checklist()
upgrade = Upgrade() if selected in ("WindowTests", "testInstalledUpgrade") else None
with subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as runner:
    proof = None
    managers = {}
    workflows = ("testBatch", "testManager", "testIntegrity")
    close_checked = False
    resize = None
    try:
        for line in runner.stdout:
            print(line, end="", flush=True)
            if "Test Case" not in line or "started" not in line:
                continue
            if "testInstalledUpgrade" in line and upgrade:
                upgrade.start()
            elif workflow := next((name for name in workflows if name in line), None):
                if workflow not in managers:
                    managers[workflow] = Manager(workflow)
            elif "testCloseWhilePending" in line and not close_checked:
                pending_close()
                close_checked = True
            elif "testDownload" in line and proof is None:
                proof = subprocess.Popen([sys.executable, "-u", root / "proof.py", "uitest"])
            elif "testResizeAndScroll" in line and resize is None:
                # No transfer is requested. Keep this window independent of
                # the live helper run and its temporary test profile.
                program = root / "Downfyn.app/Contents/MacOS/Downfyn"
                resize = subprocess.Popen([program], stdin=subprocess.DEVNULL)
        if upgrade and upgrade.check:
            upgrade.check.result()
        if not runner.wait():
            for manager in managers.values():
                manager.verify()
        if (runner.wait()
                or any(selected in ("WindowTests", name) and name not in managers for name in workflows)
                or (selected in ("WindowTests", "testCloseWhilePending") and not close_checked)
                or (selected in ("WindowTests", "testResizeAndScroll") and (resize is None or resize.wait(timeout=6)))
                or (selected in ("WindowTests", "testDownload") and (proof is None or proof.wait(timeout=12)))):
            raise SystemExit("Window automation failed")
    finally:
        if upgrade:
            upgrade.close()
        for manager in managers.values():
            manager.close()
        if resize and resize.poll() is None:
            resize.kill()
            resize.wait(timeout=6)
        if proof and proof.poll() is None:
            proof.send_signal(2)
            proof.wait(timeout=12)

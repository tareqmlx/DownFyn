"""Keep the fixture server outside the UI runner's sandbox."""
from pathlib import Path
import select
import subprocess
import sys
import time

root = Path(".local/Downfyn Proof 測試")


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


with subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as runner:
    proof = None
    close_checked = False
    try:
        for line in runner.stdout:
            print(line, end="", flush=True)
            if "Test Case" not in line or "started" not in line:
                continue
            if "testCloseWhilePending" in line and not close_checked:
                pending_close()
                close_checked = True
            elif "testDownload" in line and proof is None:
                proof = subprocess.Popen([sys.executable, "-u", root / "proof.py", "uitest"])
        if runner.wait() or not close_checked or proof is None or proof.wait(timeout=12):
            raise SystemExit("Window automation failed")
    finally:
        if proof and proof.poll() is None:
            proof.send_signal(2)
            proof.wait(timeout=12)

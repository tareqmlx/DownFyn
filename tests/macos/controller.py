"""Keep the fixture server outside the UI runner's sandbox."""
import subprocess
import sys

with subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as runner:
    proof = None
    try:
        for line in runner.stdout:
            print(line, end="", flush=True)
            if "Test Case" in line and "testDownload" in line and "started" in line and proof is None:
                proof = subprocess.Popen([sys.executable, "-u", ".local/Downfyn Proof 測試/proof.py", "uitest"])
        if runner.wait() or proof is None or proof.wait(timeout=12):
            raise SystemExit("Window automation failed")
    finally:
        if proof and proof.poll() is None:
            proof.send_signal(2)
            proof.wait(timeout=12)

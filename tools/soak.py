"""Repeat the worker's mixed queue and restart cases in isolated profiles."""
import argparse
import json
import os
import subprocess
import sys
import time

from tools import build


def soak(minutes):
    if not 1 <= minutes <= 1440:
        raise SystemExit("Choose 1 to 1440 minutes")
    program = build.BUILD / ("driver" + build.EXT)
    checksum = build.digest(program)
    started = time.monotonic()
    report = {"driver_sha256": checksum, "target": build.TARGET, "requested_minutes": minutes,
              "cycles": 0, "cases": 0, "complete": False}
    cases = [17, 14, 18, 9, 10, 15] + ([20, 21] if os.name == "posix" else [])
    path = build.BUILD / "soak.json"
    while time.monotonic() - started < minutes * 60:
        for case in cases:
            report["pending"] = case
            path.write_text(json.dumps(report, indent=2) + "\n")
            build.verify(program, checksum)
            subprocess.run([sys.executable, "-m", "tools.verify_manager", str(case)],
                           cwd=build.ROOT, check=True, timeout=240)
            report["cases"] += 1
        report["cycles"] += 1
        report["elapsed_seconds"] = int(time.monotonic() - started)
    del report["pending"]
    build.verify(program, checksum)
    report["complete"] = True
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=480)
    soak(parser.parse_args().minutes)

"""Run the shared contract through the production worker in disposable profiles."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import shutil
import sqlite3
import subprocess
import sys

from tools import build
from tools.fixtures import DIGEST, Origins


def run(program, home, origins, scenario):
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home),
               XDG_STATE_HOME=str(home), DOWNFYN_TEST_HOME=str(home))
    subprocess.run([program, str(scenario), origins.https, home], check=True, cwd=home,
                   timeout=55, env=env)
    profile = (home / "Library/Application Support" if sys.platform == "darwin" else home) / "Downfyn"
    if not (profile / "queue.db").exists() or (profile / "running").exists() or (profile / "launch.conf").exists():
        raise RuntimeError("Worker profile was not checkpointed")
    if scenario in (2, 5) and sha256((home / "first.bin").read_bytes()).hexdigest() != DIGEST:
        raise RuntimeError("Published fixture differs from expected bytes")
    if scenario in (1, 3, 4, 6, 8) and origins.log:
        raise RuntimeError(f"Unexpected transfer while paused in {scenario}")
    print("PASS native scenario", scenario, flush=True)
    return profile / "queue.db"


def interrupted_operations(program, home, origins, database, case):
    # Inject the durable state of a stopped worker at the two crash boundaries.
    # Only touch payloads in this scenario's disposable fixture directory.
    with sqlite3.connect(database) as db:
        book = json.loads(db.execute("SELECT payload FROM queue WHERE id=1").fetchone()[0])
    db.close()
    staged = list(home.glob(".downfyn-*/payload*"))
    if len(book["jobs"]) != 2 or not all(row["proof"] for row in book["jobs"]):
        raise RuntimeError("Expected two checkpointed attempts")

    def save():
        with sqlite3.connect(database) as connection:
            connection.execute("UPDATE queue SET payload=? WHERE id=1", (json.dumps(book),))
        connection.close()

    if case == 12:
        original = {path: build.digest(path) for path in staged}
        for row in book["jobs"]:
            row.update(state="Finalizing", intent="Save", proof="")
        save()
        run(program, home, origins, "unverified")
        if (home / "resume.bin").exists() or build.digest(home / "forgotten.bin") != DIGEST:
            raise RuntimeError("Unverified publication was not isolated")
        if any(build.digest(path) != expected for path, expected in original.items()):
            raise RuntimeError("Unverified files changed during recovery")
        return

    before = len(origins.log)
    book["archives"].append(book["jobs"].pop())
    for path in staged:
        path.unlink()
    for scenario, intent in (("deleted", "Delete"), ("delete", "Cancel")):
        for row in book["jobs"] + book["archives"]:
            row.update(state="Cancelled", intent=intent)
        save()
        run(program, home, origins, scenario)
        with sqlite3.connect(database) as db:
            saved = json.loads(db.execute("SELECT payload FROM queue WHERE id=1").fetchone()[0])
        db.close()
        if saved["archives"] or saved["jobs"][0]["proof"] or len(origins.log) != before:
            raise RuntimeError("Missing partials were not reconciled offline")


def main():
    engine = build.engine_dir((build.BUILD / "engine-dir").read_text().strip())
    build.engine_receipt(engine, "package")
    with TemporaryDirectory(prefix="Downfyn test ") as directory:
        root = Path(directory).resolve()
        program = root / ("driver" + build.EXT)
        helper = root / ("aria2c" + build.EXT)
        shutil.copy2(build.BUILD / program.name, program)
        shutil.copy2(engine / "aria2-1.37.0/src" / helper.name, helper)
        cases = [int(sys.argv[1])] if len(sys.argv) == 2 else range(1, 14)
        for case in cases:
            home = root / f"fixture {case} 測試"
            home.mkdir()
            with Origins(home, engine / "ssl/bin" / ("openssl" + build.EXT), https_only=True) as origins:
                shutil.copy2(origins.ca, root / "roots.crt")
                (root / "runtime.sha256").write_text(build.digest(helper) + build.digest(origins.ca))
                if case < 9:
                    origins.release.set()
                    run(program, home, origins, case)
                    continue
                origins.release.set()
                database = run(program, home, origins, "checkpoint")
                if case in (12, 13):
                    interrupted_operations(program, home, origins, database, case)
                    continue
                before = len(origins.log)
                if case == 10:
                    origins.ranges = False
                    run(program, home, origins, "refused")
                    if (home / "resume.bin").exists() or not any(h for _, _, h in origins.log[before:]):
                        raise RuntimeError("Range refusal was not preserved")
                    continue
                if case == 11:
                    origins.payload = bytes(reversed(origins.payload))
                    run(program, home, origins, "changed")
                    if (home / "resume.bin").read_bytes() != origins.payload:
                        raise RuntimeError("Fresh transfer contains old bytes")
                    if any(header for _, _, header in origins.log[before:]):
                        raise RuntimeError("Fresh transfer unexpectedly requested a range")
                    continue
                run(program, home, origins, "dismiss")
                if len(origins.log) != before:
                    raise RuntimeError("Unexpected automatic replay")
                run(program, home, origins, "resume")
                for filename in ("resume.bin", "forgotten.bin"):
                    if sha256((home / filename).read_bytes()).hexdigest() != DIGEST:
                        raise RuntimeError("Recovery fixture mismatch")
                if not any(path == "/slow" and header for _, path, header in origins.log[before:]):
                    raise RuntimeError("Missing range request")
                if any(home.glob(".downfyn-*/payload*")):
                    raise RuntimeError("Confirmed partial was not removed")


if __name__ == "__main__":
    main()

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

from tools import build, faults
from tools.fixtures import DIGEST, LARGE_SIZE, PAYLOAD, Origins


def run(program, home, origins, scenario):
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home),
               XDG_STATE_HOME=str(home), DOWNFYN_TEST_HOME=str(home))
    subprocess.run([program, str(scenario), origins.https, home], check=True, cwd=home,
                   timeout=240 if scenario == "large" else 60, env=env)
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
        cases = [*range(1, 16), 17, 18, 22]
        if os.name == "posix":
            cases.extend((19, 20, 21))
        if len(sys.argv) > 1:
            cases = [int(arg) for arg in sys.argv[1:]]
            if any(case < 1 or case > 22 for case in cases):
                raise SystemExit("Expected test cases 1 to 22")
        for case in cases:
            home = root / f"fixture {case} 測試"
            home.mkdir()
            with Origins(home, engine / "ssl/bin" / ("openssl" + build.EXT), https_only=True,
                         auth=case == 14, large=case == 16) as origins:
                shutil.copy2(origins.ca, root / "roots.crt")
                (root / "runtime.sha256").write_text(build.digest(helper) + build.digest(origins.ca))
                if case == 22:
                    run(program, home, origins, "mirror-retry")
                    build.verify(home / "retry.bin", DIGEST)
                    if [p for _, p, _ in origins.log] != ["/interrupt", "/file"]:
                        raise RuntimeError("Fresh attempt lost its approved mirror")
                    continue
                if case == 17:
                    origins.release.set()
                    run(program, home, origins, "concurrent")
                    for i in range(10):
                        build.verify(home / f"job-{i}.bin", DIGEST)
                    continue
                if case == 18:
                    origins.replace_on_retry = True
                    run(program, home, origins, "live-change")
                    if (home / "held.bin").read_bytes() != PAYLOAD[::-1] or any(h for _, _, h in origins.log):
                        raise RuntimeError("Live replacement was not isolated")
                    continue
                if case in (19, 20, 21):
                    if os.name != "posix":
                        raise RuntimeError("Requires POSIX test process and file identities")
                    if case == 19:
                        faults.transitions(run, program, home, origins)
                    else:
                        faults.abrupt(run, program, home, origins, parent=case == 21)
                    continue
                if case == 14:
                    db = run(program, home, origins, "integrity")
                    if not origins.authorized or origins.leaked or not any(p == "/public" for _, p, _ in origins.log):
                        raise RuntimeError("Header isolation failed")
                    paths = [p for _, p, _ in origins.log]
                    if "/interrupt" not in paths or "/file" not in paths:
                        raise RuntimeError("Missing mirror failover")
                    if (home / "reject.bin").exists() or (home / "empty.bin").read_bytes():
                        raise RuntimeError("Checksum or empty payload failure")
                    for name in ("mirror.bin", "auth.bin"):
                        build.verify(home / name, DIGEST)
                    for file in db.parent.glob("queue.db*"):
                        data = file.read_bytes()
                        if any(marker in data for marker in [origins.https.encode(), b"fixture-only", b"token:"]):
                            raise RuntimeError("Private data in the queue")
                    continue
                if case == 15:
                    run(program, home, origins, "import")
                    if origins.log:
                        raise RuntimeError("Paused Metalink made a request")
                    run(program, home, origins, "import-restart")
                    for name in ("first.bin", "second.bin"):
                        build.verify(home / name, DIGEST)
                    if sorted(p for _, p, _ in origins.log) != ["/file", "/unknown"]:
                        raise RuntimeError("Unexpected requests for grouped import")
                    continue
                if case == 16:
                    if shutil.disk_usage(home).free < LARGE_SIZE * 2:
                        raise RuntimeError("Insufficient space for large-file test")
                    run(program, home, origins, "large")
                    expected = sha256()
                    for offset in range(0, LARGE_SIZE, len(PAYLOAD)):
                        expected.update(PAYLOAD[:LARGE_SIZE - offset])
                    build.verify(home / "large.bin", expected.hexdigest())
                    print("PASS independent SHA-256", LARGE_SIZE, "bytes", expected.hexdigest())
                    continue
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

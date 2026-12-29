"""Integrated crash and publication cases. Only operate in an isolated test home."""
from contextlib import closing
import json
import os
import signal
import sqlite3
import subprocess
import time

from tools import build
from tools.fixtures import DIGEST, PAYLOAD


def wait_until(check, timeout=18):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(.1)
    raise RuntimeError("Test process did not reach the required transition")


def read_book(db):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        return json.loads(connection.execute("SELECT payload FROM queue WHERE id=1").fetchone()[0])


def abrupt(run, program, home, origins, parent):
    profile = home / "Library/Application Support/Downfyn" if build.SYSTEM == "macos" else home / "Downfyn"
    marker = profile / "running"
    env = dict(os.environ, HOME=str(home), XDG_STATE_HOME=str(home), DOWNFYN_TEST_HOME=str(home))
    with subprocess.Popen([program, "crash", origins.https, home], env=env, cwd=home) as driver:
        try:
            wait_until(lambda: marker.is_file() and origins.log)
            time.sleep(1)
            child = int(marker.read_text())
            owner = subprocess.check_output(["ps", "-o", "ppid=", "-p", str(child)], text=True)
            if int(owner.strip()) != driver.pid or driver.poll() is not None:
                raise RuntimeError("Unverified test helper")
            if parent:
                driver.kill()
                driver.wait(timeout=5)
                def stopped():
                    try:
                        os.kill(child, 0)
                    except ProcessLookupError:
                        return True
                    return False
                wait_until(stopped, timeout=30)
                database = run(program, home, origins, "inspect")
                if read_book(database)["jobs"][0]["state"] != "NeedsSource":
                    raise RuntimeError("Lost memory-only source was replayable")
            else:
                os.kill(child, signal.SIGKILL)
                if driver.wait(timeout=30):
                    raise RuntimeError("Worker did not recover after helper failure")
            if marker.exists() or (profile / "launch.conf").exists() or len(origins.log) != 1:
                raise RuntimeError("Unexpected replay or stale helper state")
        finally:
            if driver.poll() is None:
                driver.kill()
    print("PASS abrupt", "application" if parent else "helper", "exit and offline recovery")


def transitions(run, program, home, origins):
    # Seed real stages and row identities using the integrated worker. Recreate
    # the durable snapshots on either side of each boundary in one cold start.
    db = run(program, home, origins, "import")
    book = read_book(db)
    template = book["jobs"][0]
    book["jobs"] = []
    cases = ("Submitting", "Queued", "Running", "Paused", "Cancel", "Checking",
             "BeforeMove", "AfterMove", "Conflict", "Removed", "Changed", "WrongDigest")
    for index, case in enumerate(cases, 1):
        gid = f"{100 + index:016x}"
        stage = home / (".downfyn-" + gid)
        stage.mkdir(mode=0o700)
        row = dict(template, id=index, name=case + ".bin", gid=gid, proof="",
                   bytes=len(PAYLOAD), total=len(PAYLOAD), intent="Start",
                   stage=f"{home.stat().st_dev}:{home.stat().st_ino}:{stage.stat().st_ino}")
        if index <= 5:
            row.update(state=case if case != "Cancel" else "Running",
                       intent="Cancel" if case == "Cancel" else "Pause" if case == "Paused" else "Start")
        else:
            staged = stage / "payload"
            staged.write_bytes(PAYLOAD)
            staged.chmod(0o600)
            if build.SYSTEM == "macos":
                subprocess.run(["xattr", "-w", "com.apple.quarantine", "0081;123abc;Downfyn;", staged], check=True)
            proof = f"{staged.stat().st_dev}:{staged.stat().st_ino}:{DIGEST}"
            row.update(state="Finalizing", intent="Save", proof="" if case == "Checking" else proof)
            final = home / row["name"]
            if case == "AfterMove":
                staged.rename(final)
            elif case == "Conflict":
                final.write_bytes(b"existing")
            elif case == "Removed":
                staged.unlink()
            elif case == "Changed":
                staged.write_bytes(PAYLOAD[::-1])
            elif case == "WrongDigest":
                row["expected"] = "0" * 64
        book["jobs"].append(row)
    book.update(next=len(cases) + 1, clean=False)
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("UPDATE queue SET payload=? WHERE id=1", (json.dumps(book),))
    for _ in range(2):
        run(program, home, origins, "inspect")
        actual = read_book(db)["jobs"]
        if len(actual) != len(cases) or origins.log:
            raise RuntimeError("Queue changed or started without approval")
        for case, row in zip(cases, actual, strict=True):
            expected = ("Completed" if case in ("BeforeMove", "AfterMove") else
                        "Cancelled" if case == "Cancel" else "Interrupted" if row["id"] <= 4 else "Conflict")
            if row["state"] != expected:
                raise RuntimeError(f"Unexpected recovery state for {case}")
            final = home / row["name"]
            if case in ("Removed", "Changed", "WrongDigest") and row["proof"]:
                raise RuntimeError(f"Invalid Save as offered for {case}")
            if case == "Conflict" and not row["proof"]:
                raise RuntimeError("Intact staged file lost its Save as option")
            if expected == "Completed":
                build.verify(final, DIGEST)
            elif case == "Conflict":
                if final.read_bytes() != b"existing":
                    raise RuntimeError("Destination was replaced")
            elif final.exists():
                raise RuntimeError("Unverified bytes published")
    print("PASS repeated offline recovery at", len(cases), "transition and file-policy boundaries")

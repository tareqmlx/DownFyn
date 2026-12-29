"""Freeze and independently recheck an internal installer and matching sources.

No upload, signing credentials, profiles, trust roots or raw test logs are
accepted here. Production promotion requires a separate reviewed release.
"""
from hashlib import file_digest
import json
import subprocess
import sys
import tarfile

from tools import build, desktop, qualify

SUFFIX = {"macos": "dmg", "windows": "exe", "linux": "deb"}[build.SYSTEM]
STEM = f"Downfyn-{desktop.VERSION}-{build.TARGET}"
INSTALLER = build.OUT / f"{STEM}.{SUFFIX}"
APP_SOURCE = build.OUT / f"{STEM}-source.tar.gz"
ENGINE_SOURCE = build.OUT / f"downfyn-helper-source-{build.TARGET}.tar.gz"
MANIFEST = build.OUT / f"{STEM}-manifest.json"
SUMS = build.OUT / f"{STEM}.sha256"
RECEIPT = INSTALLER.with_suffix(".json")
ASSETS = [INSTALLER, RECEIPT, APP_SOURCE, ENGINE_SOURCE]
# Keep additions explicit. Never recurse over the checkout or local state.
SOURCES = ("LICENSE", "NOTICE.md", "README.md", ".github/workflows/native.yml",
          "pkg/transfer/metalink.blood", "engine/GPL-3.0.txt", "engine/build.sh",
          "engine/redirect.patch", "tools/desktop.py", "tools/windows.ps1", "tools/icons.py",
          "tools/fixtures.py", "tools/helper.py", "tools/proof.py", "tools/qualify.py",
          "tools/candidate.py", "tools/faults.py", "tools/verify_manager.py", "tools/soak.py",
          "docs/desktop.md", "docs/release.md", "docs/decisions.md", "docs/qualification.md",
          "docs/contract.md", "tests/test_build.py", "tests/test_publication.py", "tests/test_helper.py",
          "tests/linux/smoke.sh", "tests/macos/WindowTests.swift", "tests/macos/project.yml",
          "tests/macos/run.sh", "tests/macos/controller.py", "tests/macos/manager.py", "tests/macos/upgrade.py")


def verify_archive(path, members):
    seen = set()
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            if (member.name not in members or member.name in seen or not member.isfile() or
                    member.uname or member.gname or member.uid or member.gid):
                raise RuntimeError("Unexpected source archive member")
            with archive.extractfile(member) as data:
                if file_digest(data, "sha256").hexdigest() != members[member.name]:
                    raise RuntimeError("Source archive content mismatch")
            seen.add(member.name)
    if seen != set(members):
        raise RuntimeError("Incomplete source archive")


def source_inventory(application):
    members = application["inputs"].copy()
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=build.ROOT).decode().split("\0")
    # A new module needs explicit review before it can enter a source archive.
    if set(members) - set(tracked) - set(SOURCES):
        raise RuntimeError("Unreviewed input to application source archive")
    for name in set(members).union(SOURCES):
        path = build.ROOT / name
        if path.resolve() != path or not path.is_file() or not path.is_relative_to(build.ROOT):
            raise RuntimeError("Unsafe source input")
        if name not in members:
            members[name] = build.digest(path)
    build.check_build_paths([build.ROOT / name for name in members])
    return members


def check_installer():
    app = build.verified_application()
    receipt = json.loads(RECEIPT.read_text())
    engine = build.engine_dir((build.BUILD / "engine-dir").read_text().strip())
    if (receipt["application"] != app or receipt["target"] != build.TARGET or
            receipt["version"] != desktop.VERSION or
            receipt["helper"] != build.engine_receipt(engine, "package") or
            receipt["recipes"] != {name: build.digest(build.ROOT / "tools" / name)
                                   for name in ("desktop.py", "windows.ps1", "icons.py")}):
        raise RuntimeError("Installer receipt is stale")
    build.verify(INSTALLER, receipt["sha256"])
    sources = {".local/build/" + name: build.PINS["downloads"][name]["sha256"]
               for name in ("aria2.tar.xz", "openssl.tar.gz")}
    for name in ("engine/build.sh", "engine/redirect.patch", "engine/GPL-3.0.txt",
                 "build-inputs.json", "NOTICE.md", "LICENSE", "tools/build.py", ".github/workflows/native.yml"):
        sources[name] = build.digest(build.ROOT / name)
    verify_archive(ENGINE_SOURCE, sources)
    return source_inventory(app)


def freeze():
    members = check_installer()
    with tarfile.open(APP_SOURCE, "w:gz") as archive:
        for name in sorted(members):
            archive.add(build.ROOT / name, name, recursive=False, filter=build.public_member)
    verify_archive(APP_SOURCE, members)
    report = {"distribution": "internal fixtures only", "target": build.TARGET,
              "version": desktop.VERSION, "tools": qualify.host_tools(),
              "base_commit": qualify.output("git", "rev-parse", "HEAD"),
              "modified": bool(qualify.output("git", "status", "--porcelain")),
              "assets": {item.name: build.digest(item) for item in ASSETS}}
    MANIFEST.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="ascii")
    build.check_build_paths([MANIFEST, RECEIPT])
    build.write_checksums(SUMS, [*ASSETS, MANIFEST])


def verify():
    expected = "".join(f"{build.digest(p)}  {p.name}\n" for p in [*ASSETS, MANIFEST])
    if SUMS.read_bytes() != expected.encode("ascii"):
        raise RuntimeError("Candidate checksums changed")
    report = json.loads(MANIFEST.read_text())
    if report["assets"] != {p.name: build.digest(p) for p in ASSETS}:
        raise RuntimeError("Asset mismatch")
    verify_archive(APP_SOURCE, check_installer())
    print("PASS internal installer, matched source archives and SHA-256 list", STEM)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] != ["verify"]:
        raise SystemExit("Usage: python -m tools.candidate freeze|verify")
    verify()

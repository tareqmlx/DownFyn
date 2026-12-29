"""Test the archived proof away from the build tree and report public build facts."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import zipfile

from tools import build


def output(*command):
    return subprocess.check_output(command, cwd=build.ROOT, text=True, timeout=30).strip()


def version(text):
    match = re.search(r"\b[0-9]+(?:\.[0-9]+)+", text)
    if not match:
        raise RuntimeError("Missing tool version")
    return match[0]


def helper_compiler_version(log):
    # aria2 prints the MinGW runtime version before the GCC version on Windows.
    match = re.search(r"^Compiler:[^\r\n]*?\b(?:gcc|clang|Apple LLVM) +([0-9]+(?:\.[0-9]+)+)\b", log, re.M)
    if not match:
        raise RuntimeError("Missing helper compiler version")
    return match[1]


def imports(path):
    if build.SYSTEM == "macos":
        listing = output("otool", "-L", path)
        names = [Path(line.split(" (", 1)[0].strip()).name for line in listing.splitlines()[1:]]
    elif build.SYSTEM == "windows":
        listing = output("llvm-readobj", "--coff-imports", path)
        names = re.findall(r"^\s*Name: (\S+\.dll)\s*$", listing, re.I | re.M)
    else:
        listing = output("readelf", "-d", path)
        names = re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", listing)
    if not names or any(not re.fullmatch(r"[a-zA-Z0-9_.+-]+", name) for name in names):
        raise RuntimeError("Missing or unexpected native import")
    return sorted(set(names))


def host_tools():
    clang = "clang-19" if build.SYSTEM == "linux" else "clang"
    tools = {"clang": version(output(clang, "--version")), "python": platform.python_version()}
    if build.SYSTEM == "macos":
        tools["os"] = version(output("sw_vers", "-productVersion"))
        tools["sdk"] = version(output("xcrun", "--sdk", "macosx", "--show-sdk-version"))
        tools["xcode"] = version(output("xcodebuild", "-version"))
    elif build.SYSTEM == "windows":
        tools["os"] = version(platform.version())
        tools["lld"] = version(output("lld-link", "--version"))
        kits = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/Include"
        tools["installed_sdks"] = sorted(d.name for d in kits.iterdir()
                                         if re.fullmatch(r"10\.0\.\d+\.\d+", d.name))
        if not tools["installed_sdks"]:
            raise RuntimeError("No installed Windows SDK found")
    else:
        packages = ["libc6", "libvulkan1", "libwayland-dev", "libxcb1-dev", "libxcb-randr0-dev",
                    "libxkbcommon-dev", "libfreetype-dev", "libharfbuzz-dev", "libfontconfig-dev"]
        tools["os"] = version(platform.freedesktop_os_release()["VERSION_ID"])
        tools["packages"] = {}
        for package in packages:
            installed = output("dpkg-query", "-W", "-f=${Version}", package)
            if not re.fullmatch(r"[0-9a-zA-Z:+.~-]+", installed):
                raise RuntimeError("Unexpected package version")
            tools["packages"][package] = installed
    return tools


def inventory(root):
    engine = build.engine_dir((build.BUILD / "engine-dir").read_text().strip())
    helper = build.engine_receipt(engine, "package")
    for name, sha in helper["outputs"].items():
        build.verify(root / (Path(name).name + build.EXT), sha)
    build.verify(root / "package.lock", build.BLOOD["lock_sha256"])
    log = (engine / "version.log").read_text(encoding="utf-8", errors="replace")
    revision = output("git", "rev-parse", "HEAD")
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise RuntimeError("Unexpected git revision")
    report = {
        "target": build.TARGET, "base_commit": revision,
        "modified": bool(output("git", "status", "--porcelain")),
        "tools": host_tools(), "blood_sha256": build.digest(build.BUILD / build.COMPILER),
        "manifest_sha256": build.digest(root / "checksums.json"),
        "lock_sha256": build.digest(root / "package.lock"),
        "helper": helper,
        "helper_compiler": helper_compiler_version(log),
        "imports": {},
    }
    for name in ("aria2c", "openssl", "store", "probe", "checklist", "Downfyn"):
        path = root / (name + build.EXT)
        if name == "Downfyn" and build.SYSTEM == "macos":
            path = root / "Downfyn.app/Contents/MacOS/Downfyn"
        report["imports"][name] = imports(path)
    if build.SYSTEM == "linux":
        report["imports"]["libwgpu_native.so"] = imports(root / "libwgpu_native.so")
    dest = build.BUILD / "inventory.json"
    dest.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="ascii", newline="\n")
    build.check_build_paths([dest])


def unpack(folder):
    fmt = "zip" if build.EXT else "tar.gz"
    path = build.OUT / f"downfyn-proof-{build.TARGET}.{fmt}"
    source = build.OUT / f"downfyn-helper-source-{build.TARGET}.tar.gz"
    sums = (build.OUT / f"{build.TARGET}.sha256").read_text(encoding="ascii")
    expected = "".join(f"{build.digest(p)}  {p.name}\n" for p in (path, source))
    if sums != expected:
        raise RuntimeError("Archive checksum mismatch")
    if build.EXT:
        with zipfile.ZipFile(path) as archive:
            archive.extractall(folder)
    else:
        with tarfile.open(path) as archive:
            archive.extractall(folder, filter="data")
    root = folder / build.PROOF.name
    manifest = json.loads((root / "checksums.json").read_text())
    actual = {p.relative_to(root).as_posix(): build.digest(p) for p in root.rglob("*")
              if p.is_file() and p != root / "checksums.json"}
    if actual != manifest:
        raise RuntimeError("Packaged file inventory mismatch")
    return root


def qualify(mode):
    with TemporaryDirectory(prefix="Downfyn 測試 ") as folder:
        root = unpack(Path(folder))
        # Use absolute paths and a system-only PATH. Do not depend on a local
        # compiler, an installed aria2, or the original build directory.
        env = dict(os.environ, PATH=os.defpath, PYTHONNOUSERSITE="1")
        if os.name == "nt":
            env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
        env.pop("PYTHONPATH", None)
        command = [sys.executable, "-Bu", root / "proof.py", mode]
        if mode == "test":
            inventory(root)
            if build.SYSTEM == "linux":
                renderer = root / "libwgpu_native.so"
                hidden = renderer.rename(Path(folder) / renderer.name)
                try:
                    result = subprocess.run([*command[:-1], "smoke"], cwd=folder, env=env,
                                            capture_output=True, timeout=10)
                    if not result.returncode or b"Renderer missing. Restore libwgpu_native.so" not in result.stderr:
                        raise RuntimeError("Missing renderer was not diagnosed")
                finally:
                    hidden.rename(renderer)
                print("PASS missing renderer diagnostic", flush=True)
        subprocess.run(command, cwd=folder, env=env, check=True)


if __name__ == "__main__":
    if sys.argv[1:] not in (["test"], ["smoke"]):
        raise SystemExit("Usage: python -m tools.qualify test|smoke")
    qualify(sys.argv[1])

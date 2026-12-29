"""Prepare the locked native toolchain, build, test and stage a relocatable proof."""
from hashlib import file_digest
from pathlib import Path, PureWindowsPath
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".local/build"
OUT = ROOT / ".local/artifacts"
PINS = json.loads((ROOT / "build-inputs.json").read_text())
BLOOD = PINS["blood"]
EXT = ".exe" if os.name == "nt" else ""
SYSTEM = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}[platform.system()]
ARCH = {"AMD64": "x86_64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
TARGET = SYSTEM + "-" + ARCH
PROOF = ROOT / ".local/Downfyn Proof 測試"


def digest(file):
    with file.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify(file, expected):
    if digest(file) != expected:
        raise SystemExit(f"SHA-256 mismatch for {file.name}")


def download(filename, url, sha256):
    path = BUILD / filename
    if not path.exists():
        tmp = path.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "3", "--proto", "=https", url, "-o", tmp], check=True)
        verify(tmp, sha256)
        tmp.replace(path)
    verify(path, sha256)
    return path


def fetch():
    BUILD.mkdir(parents=True, exist_ok=True)
    verify(ROOT / "engine/redirect.patch", PINS["patch"])
    version = BLOOD["version"]
    suffix = ".zip" if EXT else ".tar.gz"
    url = f"https://github.com/anomalyco/blood/releases/download/v{version}/blood-{version}-{TARGET}{suffix}"
    archive = download("blood" + suffix, url, BLOOD["archives"][TARGET])
    if EXT:
        with zipfile.ZipFile(archive) as files:
            files.extractall(BUILD)
    else:
        with tarfile.open(archive) as files:
            files.extractall(BUILD, filter="data")
    for name, spec in PINS["downloads"].items():
        if not name.startswith("wgpu") or SYSTEM == "linux":
            download(name, **spec)
    if SYSTEM == "linux":
        with zipfile.ZipFile(BUILD / "wgpu.zip") as files:
            files.extractall(BUILD / "wgpu")
    source = BUILD / "source"
    if not source.exists():
        subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "--depth=1",
                        "--branch", "v" + version, "https://github.com/anomalyco/blood.git", source], check=True)
    revision = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if revision != BLOOD["commit"]:
        raise SystemExit("Blood source mismatch")
    subprocess.run(["git", "-C", source, "diff", "--exit-code", "HEAD"], check=True)
    original = digest(ROOT / "package.lock")
    subprocess.run([BUILD / ("blood" + EXT), "pkg", "fetch"], check=True, cwd=ROOT)
    verify(ROOT / "package.lock", original)
    blood("pkg", "fetch")


def blood(*args, cwd=ROOT):
    env = dict(os.environ, BLOOD_CPU="generic", BLOOD_TOOLCHAIN_AUTO="0")
    if SYSTEM == "linux":
        env["BLOOD_CC"] = str(ROOT / "tools/wgpu-cc")
    if SYSTEM == "macos":
        env["MACOSX_DEPLOYMENT_TARGET"] = "15.0"
    command = [BUILD / ("blood" + EXT), "--frozen", *args]
    print("blood", args[0], flush=True)
    subprocess.run(command, check=True, env=env, cwd=cwd)


def compile_all():
    blood("--version")
    blood("build", "ui.checklist.main", "--release", "-o", BUILD / ("checklist" + EXT), cwd=BUILD / "source")
    blood("check")
    blood("lint")
    blood("test")
    for name in ("store", "probe", "downfyn"):
        filename = "Downfyn" if name == "downfyn" else name
        blood("build", name + ".main", "--release", "-o", BUILD / (filename + EXT))


def public_member(member):
    # tarfile otherwise records the builder's account and group on every file.
    return member.replace(uid=0, gid=0, uname="", gname="", deep=False)


def build_roots():
    roots = {ROOT, Path(__file__).absolute().parents[1], Path.home(), Path.home().resolve()}
    logical = os.environ.get("PWD")
    if logical and Path(logical).resolve() == ROOT:
        roots.add(Path(logical))
    if os.name == "nt":
        # Ask the filesystem for real 8.3 aliases. Short names can be disabled.
        import ctypes
        short = ctypes.windll.kernel32.GetShortPathNameW
        buffer = ctypes.create_unicode_buffer(32768)
        for root in tuple(roots):
            if 0 < short(str(root), buffer, len(buffer)) < len(buffer):
                roots.add(Path(buffer.value))
    return roots


def path_markers(roots):
    paths = set()
    for root in roots:
        if root.parent == root:
            continue
        paths.add(root.as_posix() + "/")
        if isinstance(root, PureWindowsPath):
            paths.add(str(root) + "\\")
            if root.drive.endswith(":"):
                paths.add("/" + root.drive[0] + root.as_posix()[2:] + "/")
    return {p.encode(codec) for p in paths for codec in ("utf-8", "utf-16-le")}


def check_build_paths(files):
    markers = path_markers(build_roots())
    if os.name == "nt":
        markers = {m.lower() for m in markers}
    for path in files:
        data = path.read_bytes()
        if os.name == "nt":
            data = data.lower()
        if any(marker in data for marker in markers):
            raise SystemExit(f"Local build path in {path.name}. Rebuild before packaging.")


def write_checksums(path, archives):
    path.write_text("".join(f"{digest(p)}  {p.name}\n" for p in archives),
                    encoding="ascii", newline="\n")


def package():
    engine = BUILD / (BUILD / "engine-dir").read_text().strip()
    aria = engine / "aria2-1.37.0"
    verify(ROOT / "engine/redirect.patch", PINS["patch"])
    # Never add stale or unrelated files from a previous staging run to an archive.
    if PROOF.exists():
        previous = BUILD / "previous"
        previous.mkdir(exist_ok=True)
        PROOF.rename(previous / os.urandom(8).hex())
    PROOF.mkdir()
    OUT.mkdir(exist_ok=True)
    licenses = PROOF / "licenses"
    licenses.mkdir(exist_ok=True)
    for name in ("COPYING", "LICENSE.OpenSSL", "AUTHORS"):
        shutil.copy2(aria / name, licenses / ("aria2-" + name))
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md", "UNICODE-LICENSE.txt"):
        shutil.copy2(BUILD / name, licenses / ("Blood-" + name))
    shutil.copy2(engine / "openssl-3.5.10/LICENSE.txt", licenses / "OpenSSL.txt")
    shutil.copy2(ROOT / "engine/GPL-3.0.txt", licenses)
    for name in ("LICENSE", "NOTICE.md", "build-inputs.json", "package.lock"):
        shutil.copy2(ROOT / name, PROOF)
    for name in ("fixtures.py", "helper.py", "proof.py"):
        shutil.copy2(ROOT / "tools" / name, PROOF)
    for name in ("store", "probe", "checklist"):
        shutil.copy2(BUILD / (name + EXT), PROOF)
    shutil.copy2(aria / ("src/aria2c" + EXT), PROOF)
    shutil.copy2(engine / ("ssl/bin/openssl" + EXT), PROOF)
    if SYSTEM == "macos":
        bundle = PROOF / "Downfyn.app/Contents"
        (bundle / "MacOS").mkdir(parents=True, exist_ok=True)
        (bundle / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleName": "Downfyn", "CFBundleExecutable": "Downfyn",
            "CFBundleIdentifier": "org.downfyn.proof", "CFBundlePackageType": "APPL",
            "CFBundleVersion": "1", "LSMinimumSystemVersion": "15.0", "NSHighResolutionCapable": True
        }))
        shutil.copy2(BUILD / "Downfyn", bundle / "MacOS")
    else:
        shutil.copy2(BUILD / ("Downfyn" + EXT), PROOF)
    if SYSTEM == "linux":
        shutil.copy2(BUILD / "wgpu/lib/libwgpu_native.so", PROOF)
        shutil.copy2(BUILD / "wgpu-license.txt", licenses)
    files = [p for p in sorted(PROOF.rglob("*")) if p.is_file()
             and "__pycache__" not in p.parts and p.name != "checksums.json"]
    check_build_paths(files)
    manifest = {p.relative_to(PROOF).as_posix(): digest(p) for p in files}
    checksums = PROOF / "checksums.json"
    checksums.write_text(json.dumps(manifest, indent=2) + "\n")
    fmt = "zip" if EXT else "tar.gz"
    dest = OUT / f"downfyn-proof-{TARGET}.{fmt}"
    with (zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) if EXT else tarfile.open(dest, "w:gz")) as archive:
        for file in files + [checksums]:
            arcname = file.relative_to(PROOF.parent)
            if EXT:
                archive.write(file, arcname)
            else:
                archive.add(file, arcname, filter=public_member)
    source = OUT / f"downfyn-helper-source-{TARGET}.tar.gz"
    with tarfile.open(source, "w:gz") as archive:
        for name in ("aria2.tar.xz", "openssl.tar.gz"):
            verify(BUILD / name, PINS["downloads"][name]["sha256"])
            archive.add(BUILD / name, ".local/build/" + name, filter=public_member)
        for name in ("engine/build.sh", "engine/redirect.patch", "engine/GPL-3.0.txt", "build-inputs.json", "NOTICE.md", "LICENSE", "tools/build.py",
                     ".github/workflows/native.yml"):
            archive.add(ROOT / name, name, filter=public_member)
    write_checksums(OUT / f"{TARGET}.sha256", (dest, source))
    print("Staged proof and helper sources for", TARGET)


if __name__ == "__main__":
    if sys.version_info < (3, 13):
        raise SystemExit("Use Python 3.13 or newer")
    if TARGET not in PINS["targets"]:
        raise SystemExit(f"Unsupported proof host {TARGET}")
    {"fetch": fetch, "compile": compile_all, "package": package}[sys.argv[1]]()

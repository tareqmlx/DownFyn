"""Prepare the locked native toolchain, build, test and stage a relocatable proof."""
from hashlib import file_digest
from pathlib import Path, PureWindowsPath
import json
import os
import platform
import plistlib
import re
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
COMPILER = "bin/blood.exe" if EXT else "blood"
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


def engine_inputs():
    verify(ROOT / "engine/redirect.patch", PINS["patch"])
    inputs = {"engine/build.sh": digest(ROOT / "engine/build.sh"), "engine/redirect.patch": PINS["patch"]}
    for name in ("aria2.tar.xz", "openssl.tar.gz"):
        expected = PINS["downloads"][name]["sha256"]
        verify(BUILD / name, expected)
        inputs[name] = expected
    return inputs


def engine_dir(name):
    if not re.fullmatch(r"engine\.[a-zA-Z0-9]{8}", name) or (BUILD / name).is_symlink():
        raise SystemExit("Invalid helper build directory")
    return BUILD / name


def engine_outputs(engine):
    return {name: digest(engine / (name + EXT)) for name in ("aria2-1.37.0/src/aria2c", "ssl/bin/openssl")}


def engine_receipt(engine, step):
    # Verify the archives before extraction, then tie the binaries to the same
    # source, patch and recipe. Never re-label a cached binary during packaging.
    receipt = engine / "receipt.json"
    inputs = {"target": TARGET, "inputs": engine_inputs()}
    if step == "engine-inputs":
        with receipt.open("x") as stream:
            json.dump(inputs, stream)
        return
    if not receipt.is_file():
        raise SystemExit("Missing helper build receipt. Run bash engine/build.sh again.")
    saved = json.loads(receipt.read_text())
    complete = {**inputs, "outputs": engine_outputs(engine)}
    if step == "engine-built" and saved == inputs:
        receipt.write_text(json.dumps(complete))
    elif step != "package" or saved != complete:
        raise SystemExit("Helper build changed. Run bash engine/build.sh again.")
    return complete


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
    check_workspace()
    # An empty cache needs one online fetch. The compiler refuses to populate
    # it in frozen mode. Require the reviewed lock on both sides of this step.
    subprocess.run([BUILD / COMPILER, "pkg", "fetch"], check=True, cwd=ROOT,
                   env=dict(os.environ, BLOOD_TOOLCHAIN="local", BLOOD_TOOLCHAIN_AUTO="0"))
    verify(ROOT / BLOOD["packages"], BLOOD["lock_sha256"])
    blood("pkg", "fetch")


def check_workspace():
    verify(ROOT / BLOOD["packages"], BLOOD["lock_sha256"])
    suffix = ".zip" if EXT else ".tar.gz"
    archive = BUILD / ("blood" + suffix)
    verify(archive, BLOOD["archives"][TARGET])
    with (zipfile.ZipFile(archive) if EXT else tarfile.open(archive)) as files:
        with (files.open(COMPILER) if EXT else files.extractfile(COMPILER)) as member:
            verify(BUILD / COMPILER, file_digest(member, "sha256").hexdigest())
    source = BUILD / "source"
    revision = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if revision != BLOOD["commit"]:
        raise SystemExit("Blood source mismatch")
    if subprocess.check_output(["git", "-C", source, "status", "--porcelain"]):
        raise SystemExit("Blood source tree changed")


def blood(*args, cwd=ROOT):
    env = dict(os.environ, BLOOD_CPU="generic", BLOOD_TOOLCHAIN_AUTO="0", BLOOD_TOOLCHAIN="local")
    if SYSTEM == "linux":
        env["BLOOD_CC"] = str(ROOT / "tools/wgpu-cc")
    if SYSTEM == "macos":
        env["MACOSX_DEPLOYMENT_TARGET"] = "15.0"
    command = [BUILD / COMPILER, "--frozen", *args]
    print("blood", args[0], flush=True)
    subprocess.run(command, check=True, env=env, cwd=cwd)


def application_inputs():
    # Only code and the explicitly selected toolchain inputs belong in this
    # receipt. Never record absolute directories, account names or environment.
    paths = [ROOT / name for name in ("workspace.blood", "package.lock", "build-inputs.json",
                                      "tools/build.py", "tools/wgpu-cc")]
    for folder in ("app", "pkg"):
        paths.extend(p for p in (ROOT / folder).rglob("*")
                     if p.suffix in {".blood", ".c", ".m", ".inc", ".h"} and p.is_file())
    if any(p.is_symlink() or p.resolve() != p for p in paths):
        raise SystemExit("Unexpected source link")
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(paths)}


def application_receipt():
    return {"target": TARGET, "inputs": application_inputs(), "compiler": digest(BUILD / COMPILER),
            "cpu": "generic", "profile": "release", "outputs": {
                name: digest(BUILD / (name + EXT))
                for name in ("checklist", "store", "probe", "Downfyn", "manager", "driver")}}


def verified_application():
    path = BUILD / "application.json"
    if not path.is_file() or json.loads(path.read_text()) != application_receipt():
        raise SystemExit("Application build changed. Recompile before packaging.")
    return json.loads(path.read_text())


def compile_all():
    check_workspace()
    inputs = application_inputs()
    blood("--version")
    blood("build", "ui.checklist.main", "--release", "-o", BUILD / ("checklist" + EXT), cwd=BUILD / "source")
    blood("check")
    blood("lint")
    blood("test")
    blood("test", "--release")
    for name in ("store", "probe", "downfyn", "manager", "driver"):
        filename = "Downfyn" if name == "downfyn" else name
        blood("build", name + ".main", "--release", "-o", BUILD / (filename + EXT))
    receipt = application_receipt()
    if inputs != receipt["inputs"]:
        raise SystemExit("Source changed during compilation")
    (BUILD / "application.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")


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
    verified_application()
    verify(ROOT / BLOOD["packages"], BLOOD["lock_sha256"])
    engine = engine_dir((BUILD / "engine-dir").read_text().strip())
    engine_receipt(engine, "package")
    aria = engine / "aria2-1.37.0"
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
    if sys.argv[1] in ("engine-inputs", "engine-built"):
        engine_receipt(engine_dir(sys.argv[2]), sys.argv[1])
    else:
        {"fetch": fetch, "compile": compile_all, "package": package}[sys.argv[1]]()

"""Internal, fixture-only installers. No release account or machine-wide trust edits."""
from pathlib import Path
import json
import plistlib
import shutil
import subprocess
import tempfile

from tools import build, icons

VERSION = "0.8.0"
BINARY = "Downfyn" + build.EXT
HELPER = "aria2c" + build.EXT


def stage(folder):
    engine = build.engine_dir((build.BUILD / "engine-dir").read_text().strip())
    build.engine_receipt(engine, "package")
    build.verify(build.BUILD / "ca.pem", build.PINS["downloads"]["ca.pem"]["sha256"])
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(build.BUILD / ("manager" + build.EXT), folder / BINARY)
    shutil.copy2(engine / "aria2-1.37.0/src" / HELPER, folder)
    resources = folder.parent / "Resources" if build.SYSTEM == "macos" else folder
    resources.mkdir(exist_ok=True)
    shutil.copy2(build.BUILD / "ca.pem", resources / "roots.crt")
    if build.SYSTEM == "linux":
        shutil.copy2(build.BUILD / "wgpu/lib/libwgpu_native.so", folder)
    if build.SYSTEM == "macos":
        subprocess.run(["codesign", "--force", "--sign", "-", folder / HELPER], check=True)
    (resources / "runtime.sha256").write_text(build.digest(folder / HELPER) + build.digest(resources / "roots.crt"))
    notices = resources
    shutil.copytree(build.PROOF / "licenses", notices / "licenses")
    for name in ("LICENSE", "NOTICE.md", "build-inputs.json", "package.lock"):
        shutil.copy2(build.ROOT / name, notices)
    build.check_build_paths([p for p in notices.rglob("*") if p.is_file()] + [folder / BINARY, folder / HELPER])


def macos(tmp, out):
    app = tmp / "Downfyn.app"
    stage(app / "Contents/MacOS")
    (app / "Contents/Resources/Downfyn.icns").write_bytes(icons.icns())
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "Downfyn", "CFBundleIdentifier": "org.downfyn.internal",
        "CFBundleExecutable": "Downfyn", "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": VERSION, "CFBundleVersion": "8", "CFBundleIconFile": "Downfyn.icns",
        "LSMinimumSystemVersion": "15.0", "NSHighResolutionCapable": True,
    }))
    subprocess.run(["codesign", "--force", "--sign", "-", app], check=True)
    subprocess.run(["codesign", "--verify", "--strict", "--deep", app], check=True)
    (tmp / "Applications").symlink_to("/Applications")
    subprocess.run(["hdiutil", "create", "-ov", "-srcfolder", tmp, "-volname", "Downfyn Internal",
                    "-format", "UDZO", out], check=True)
    subprocess.run(["hdiutil", "verify", out], check=True)


def linux(tmp, out):
    stage(tmp / "opt/downfyn")
    icon = tmp / "usr/share/icons/hicolor/256x256/apps/downfyn.png"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(icons.png(256))
    listing = subprocess.check_output(["readelf", "-d", tmp / "opt/downfyn/Downfyn"], text=True)
    if "$ORIGIN" not in listing or "/usr/local/" in listing:
        raise RuntimeError("Unexpected Vulkan loader search path")
    desktop = tmp / "usr/share/applications/downfyn.desktop"
    desktop.parent.mkdir(parents=True)
    desktop.write_text("[Desktop Entry]\nType=Application\nName=Downfyn\nExec=/opt/downfyn/Downfyn\n"
                       "Icon=downfyn\nTerminal=false\nCategories=Network;FileTransfer;\n")
    (tmp / "DEBIAN").mkdir()
    (tmp / "DEBIAN/control").write_text(f"""Package: downfyn-internal
Version: {VERSION}
Architecture: amd64
Maintainer: Downfyn contributors
Depends: libvulkan1, libwayland-client0, libxcb1, libxcb-randr0, libxkbcommon0, libfreetype6, libharfbuzz0b, libfontconfig1, libglib2.0-0t64, libssl3t64
Description: Downfyn internal loopback transfer build
""")
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", tmp, out], check=True)
    subprocess.run(["dpkg-deb", "--info", out], check=True)
    with tempfile.TemporaryDirectory() as extracted:
        subprocess.run(["dpkg-deb", "--extract", out, extracted], check=True)
        for file in tmp.rglob("*"):
            if file.is_file() and "DEBIAN" not in file.parts:
                build.verify(Path(extracted) / file.relative_to(tmp), build.digest(file))


def windows(tmp, out):
    stage(tmp / "runtime")
    (tmp / "runtime/Downfyn.ico").write_bytes(icons.ico())
    # Generate an ephemeral, untrusted test certificate only in the current
    # account. Never export a private key or install a trusted root.
    subprocess.run(["pwsh", "-NoProfile", "-File", build.ROOT / "tools/windows.ps1",
                    tmp, out, VERSION], check=True)


def package():
    application = build.verified_application()
    ext = {"macos": "dmg", "linux": "deb", "windows": "exe"}[build.SYSTEM]
    build.OUT.mkdir(exist_ok=True)
    out = build.OUT / f"Downfyn-{VERSION}-{build.TARGET}.{ext}"
    with tempfile.TemporaryDirectory(dir=build.BUILD) as directory:
        recipes = {"macos": macos, "linux": linux, "windows": windows}
        recipes[build.SYSTEM](Path(directory), out)
    helper = build.engine_dir((build.BUILD / "engine-dir").read_text().strip())
    report = {"version": VERSION, "target": build.TARGET, "sha256": build.digest(out),
              "application": application, "helper": build.engine_receipt(helper, "package"),
              "recipes": {name: build.digest(build.ROOT / "tools" / name)
                          for name in ("desktop.py", "icons.py", "windows.ps1")},
              "trust": {"macos": "ad hoc", "windows": "ephemeral self-signed",
                        "linux": "SHA-256 only"}[build.SYSTEM]}
    out.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    build.check_build_paths([out.with_suffix(".json")])
    print(f"Internal {out.name} {report['sha256']}")


if __name__ == "__main__":
    package()

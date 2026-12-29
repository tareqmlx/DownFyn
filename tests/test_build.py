"""Privacy checks for the public proof archives."""
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
import os
import tarfile

from tools import build, qualify


class PackagingTests(TestCase):
    def test_locked_inputs_and_source_revision_agree(self):
        pin = build.BLOOD
        lock = build.ROOT / pin["packages"]
        build.verify(lock, pin["lock_sha256"])
        deps = lock.read_text().split("LockedDep {")[1:]
        self.assertTrue(deps)
        for dep in deps:
            self.assertIn(f'commit: "{pin["commit"]}"', dep)
        build.verify(build.ROOT / "engine/redirect.patch", build.PINS["patch"])

    def test_engine_receipt_rejects_stale_recipe_and_binary(self):
        with TemporaryDirectory() as folder, patch.object(build, "engine_inputs", return_value={"patch": "v1"}) as inputs:
            engine = Path(folder)
            for name in ("aria2-1.37.0/src/aria2c", "ssl/bin/openssl"):
                binary = engine / (name + build.EXT)
                binary.parent.mkdir(parents=True)
                binary.write_bytes(b"fixture")
            with self.assertRaises(SystemExit):
                build.engine_receipt(engine, "package")
            build.engine_receipt(engine, "engine-inputs")
            with self.assertRaises(SystemExit):
                build.engine_receipt(engine, "package")
            build.engine_receipt(engine, "engine-built")
            build.engine_receipt(engine, "package")
            inputs.return_value = {"patch": "v2"}
            with self.assertRaises(SystemExit):
                build.engine_receipt(engine, "package")
            inputs.return_value = {"patch": "v1"}
            binary.write_bytes(b"changed")
            with self.assertRaises(SystemExit):
                build.engine_receipt(engine, "package")

    def test_helper_compiler_version_ignores_runtime_and_build_versions(self):
        for compiler, expected in [
            ("mingw-w64 13.0.0 (stable) / gcc 15.2.0", "15.2.0"),
            ("Apple LLVM 21.0.0 (clang-2100.5.3.3)", "21.0.0"),
            ("gcc 13.3.0", "13.3.0"),
            ("clang 19.1.7", "19.1.7"),
        ]:
            log = f"aria2 version 1.37.0\nCompiler: {compiler}\n"
            self.assertEqual(qualify.helper_compiler_version(log), expected)
        with self.assertRaises(RuntimeError):
            qualify.helper_compiler_version("Compiler: mingw-w64 13.0.0\n")

    def test_native_inventory_keeps_only_import_names(self):
        for system, listing, expected in [
            ("macos", "/private/build/app:\n\t/usr/lib/libSystem.B.dylib (version 1)", "libSystem.B.dylib"),
            ("windows", "File: C:/private/build/app.exe\nImport {\n  Name: USER32.dll\n}", "USER32.dll"),
            ("linux", " (NEEDED)     Shared library: [libwgpu_native.so]", "libwgpu_native.so"),
        ]:
            with patch.object(build, "SYSTEM", system), patch.object(qualify, "output", return_value=listing):
                self.assertEqual(qualify.imports(Path("app")), [expected])
        with patch.object(build, "SYSTEM", "linux"), patch.object(
                qualify, "output", return_value=" (NEEDED) Shared library: [/private/build/lib.so]"):
            with self.assertRaises(RuntimeError):
                qualify.imports(Path("app"))

    def test_checksum_bytes_are_portable(self):
        with TemporaryDirectory() as folder:
            archive = Path(folder) / "sample.tar.gz"
            archive.write_bytes(b"sample")
            dest = Path(folder) / "sample.sha256"
            build.write_checksums(dest, [archive])
            self.assertEqual(dest.read_bytes(), f"{build.digest(archive)}  sample.tar.gz\n".encode("ascii"))

    def test_home_outside_checkout(self):
        with TemporaryDirectory() as folder:
            home = Path(folder).resolve() / "builder"
            home.mkdir()
            binary = home.parent / "binary"
            binary.write_bytes(str(home / "cache" / "sdk").encode())
            with patch.object(Path, "home", return_value=home):
                self.assertIn(home, build.build_roots())
                with self.assertRaises(SystemExit):
                    build.check_build_paths([binary])

    @skipUnless(os.name == "nt", "requires Windows file aliases")
    def test_windows_short_name_lookup(self):
        import ctypes
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve() / "Long workspace name"
            root.mkdir()
            alias = ctypes.create_unicode_buffer(32768)
            length = ctypes.windll.kernel32.GetShortPathNameW(str(root), alias, len(alias))
            self.assertTrue(0 < length < len(alias))
            if Path(alias.value).name == root.name:
                self.skipTest("8.3 aliases disabled")
            with patch.object(build, "ROOT", root):
                self.assertIn(Path(alias.value), build.build_roots())

    def test_owner_is_neutral_and_execute_bit_survives(self):
        member = tarfile.TarInfo("helper")
        member.uid, member.gid = 501, 20
        member.uname, member.gname, member.mode = "builder", "group", 0o755
        public = build.public_member(member)
        self.assertEqual((public.uid, public.gid, public.uname, public.gname), (0, 0, "", ""))
        self.assertEqual(public.mode, 0o755)

    def test_windows_paths(self):
        roots = {PureWindowsPath("D:/Workspace/Build Area"), PureWindowsPath("D:/WORKSP~1/BUILDA~1")}
        with TemporaryDirectory() as folder:
            binary = Path(folder) / "binary"
            with patch.object(build, "build_roots", return_value=roots), patch.object(os, "name", "nt"):
                for path in ("d:/workspace/BUILD AREA/lib", r"D:\Workspace\Build Area\src",
                             "/d/Workspace/Build Area/obj", r"d:\worksp~1\builda~1\bin"):
                    for encoding in ("utf-8", "utf-16-le"):
                        binary.write_bytes(b"prefix" + path.encode(encoding) + b"suffix")
                        with self.assertRaises(SystemExit):
                            build.check_build_paths([binary])
                binary.write_bytes(b"d:/workspace/build area-other/bin")
                build.check_build_paths([binary])

    def test_logical_and_resolved_paths(self):
        with TemporaryDirectory() as folder:
            actual = Path(folder).resolve() / "actual"
            actual.mkdir()
            alias = actual.parent / "alias"
            try:
                alias.symlink_to(actual, target_is_directory=True)
            except OSError as error:
                self.skipTest(str(error))
            binary = actual / "binary"
            with patch.object(build, "ROOT", actual), patch.dict(os.environ, PWD=str(alias)):
                for path in (actual, alias):
                    self.assertIn(path, build.build_roots())
                    binary.write_bytes(str(path / "obj").encode())
                    with self.assertRaises(SystemExit):
                        build.check_build_paths([binary])

    def test_candidate_rejects_unlisted_duplicate_and_modified_source(self):
        from tools import candidate
        with TemporaryDirectory() as folder:
            path = Path(folder) / "source"
            path.write_text("original")
            allowed = {"source": build.digest(path)}
            dest = Path(folder) / "test.tar.gz"
            for names in (["source"], ["source", "source"], ["source", "private"], []):
                with tarfile.open(dest, "w:gz") as archive:
                    for name in names:
                        archive.add(path, name, filter=build.public_member)
                if names == ["source"]:
                    candidate.verify_archive(dest, allowed)
                    with self.assertRaises(RuntimeError):
                        candidate.verify_archive(dest, {"source": "changed"})
                else:
                    with self.assertRaises(RuntimeError):
                        candidate.verify_archive(dest, allowed)

    def test_application_receipt_detects_source_and_binary_drift(self):
        with TemporaryDirectory() as folder, patch.object(build, "BUILD", Path(folder)), \
                patch.object(build, "application_receipt", return_value={"source": "a", "binary": "b"}) as actual:
            with self.assertRaises(SystemExit):
                build.verified_application()
            (Path(folder) / "application.json").write_text('{"source":"a","binary":"b"}')
            self.assertEqual(build.verified_application(), actual.return_value)
            for key in ("source", "binary"):
                actual.return_value = {"source": "a", "binary": "b", key: "changed"}
                with self.assertRaises(SystemExit):
                    build.verified_application()

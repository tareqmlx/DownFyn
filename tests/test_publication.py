"""Exercise the native publication boundary with real disposable files."""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

ROOT = Path(__file__).resolve().parents[1]


@skipUnless(os.name == "posix" and shutil.which("cc"), "POSIX adapter tests require a C compiler")
class Publication(TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        lib = Path(temp.name) / "platform.so"
        command = ["cc", "-shared", "-fPIC", ROOT / "pkg/transfer/platform.c", "-o", lib]
        if sys.platform == "darwin":
            command.extend(["-framework", "CoreFoundation"])
        else:
            command.append("-lcrypto")
        subprocess.run(command, check=True)
        host = ctypes.CDLL(str(lib)).df_host
        host.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint64,
                         ctypes.c_char_p, ctypes.c_size_t]
        cls.host = host

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.gid = "00000000000000ab"
        self.file = self.folder / (".downfyn-" + self.gid) / "payload"
        self.other = self.folder / "untouched"
        self.name = "received.bin"
        self.final = self.folder / self.name
        self.proof = self.directory = ""
        self.directory = self.call(10)
        self.assertTrue(self.directory)
        self.assertTrue(self.call(12))
        self.file.write_bytes(b"held")

    def call(self, op, size=4):
        out = ctypes.create_string_buffer(4096)
        args = "\n".join((str(self.folder), self.gid, self.name, self.directory, self.proof)).encode()
        length = self.host(op, args, len(args), size, out, len(out))
        return out.raw[:length].decode()

    def approve(self):
        self.proof = self.call(14)
        self.assertTrue(self.proof)

    def test_no_replace_and_recovery_at_both_sides_of_move(self):
        self.approve()
        self.final.write_bytes(b"user")
        self.assertFalse(self.call(15))
        self.assertFalse(self.call(16))
        self.assertEqual(self.final.read_bytes(), b"user")
        self.name = "different.bin"
        self.assertTrue(self.call(15))
        self.assertTrue(self.call(16))
        self.assertFalse(self.call(15))
        self.assertEqual(self.final.read_bytes(), b"user")
        new = self.folder / self.name
        self.assertEqual(new.read_bytes(), b"held")
        self.assertEqual(new.stat().st_mode & 0o777, 0o600)
        new.write_bytes(b"edit")
        self.assertFalse(self.call(16))

    def test_missing_and_changed_payloads_stop_publication(self):
        self.assertFalse(self.call(14, 5))
        self.approve()
        self.file.write_bytes(b"edit")
        self.assertFalse(self.call(15))
        self.file.unlink()
        self.assertFalse(self.call(15))
        self.assertFalse(self.file.exists())
        self.assertFalse(self.final.exists())

    def test_absence_requires_the_original_directory_and_both_files_gone(self):
        control = self.file.with_suffix(".aria2")
        self.assertFalse(self.call(19))
        control.write_bytes(b"checkpoint")
        self.file.unlink()
        self.assertFalse(self.call(19))
        control.unlink()
        self.assertTrue(self.call(19))
        self.file.symlink_to(self.other)
        self.assertFalse(self.call(19))
        self.file.parent.rename(self.folder / "moved")
        self.assertFalse(self.call(14))
        self.assertFalse(self.call(19))
        self.file.parent.mkdir(mode=0o700)
        self.assertFalse(self.call(19))

    def test_links_and_substituted_directory_are_rejected(self):
        self.approve()
        self.file.rename(self.other)
        self.file.symlink_to(self.other)
        self.assertFalse(self.call(14))
        self.assertFalse(self.call(15))
        self.file.unlink()
        os.link(self.other, self.file)
        self.assertFalse(self.call(14))
        self.file.parent.rename(self.folder / "moved")
        self.file.parent.mkdir(mode=0o700)
        self.file.write_bytes(b"held")
        self.assertFalse(self.call(14))
        self.assertFalse(self.call(15))
        self.assertEqual(self.other.read_bytes(), b"held")

    def test_partial_pair_must_match_and_unrelated_files_survive(self):
        sibling = self.file.parent / "unrelated"
        sibling.write_bytes(b"keep")
        control = self.file.with_suffix(".aria2")
        control.write_bytes(bytes(32))
        self.proof = self.call(13)
        control.write_bytes(b"changed")
        self.assertFalse(self.call(18))
        self.assertFalse(self.call(17))
        self.assertEqual(self.file.read_bytes(), b"held")
        self.proof = self.call(13)
        self.assertTrue(self.call(17))
        self.assertFalse(self.file.exists())
        self.assertFalse(control.exists())
        self.assertEqual(sibling.read_bytes(), b"keep")

    def test_empty_file_is_distinct_from_missing(self):
        self.file.write_bytes(b"")
        self.proof = self.call(14, 0)
        self.assertTrue(self.proof)
        self.assertTrue(self.call(15, 0))
        self.assertTrue(self.call(16, 0))
        self.assertEqual(self.final.read_bytes(), b"")

    def test_policy_must_survive_until_publication(self):
        self.approve()
        self.file.chmod(0o700)
        self.assertFalse(self.call(15))
        self.assertFalse(self.final.exists())
        self.assertFalse(self.call(20))
        self.assertTrue(self.file.exists())

    @skipUnless(sys.platform == "darwin", "macOS quarantine and normalization")
    def test_quarantine_removal_blocks_publication_and_recovery(self):
        self.approve()
        subprocess.run(["xattr", "-d", "com.apple.quarantine", self.file], check=True)
        self.assertFalse(self.call(15))
        self.approve()
        self.assertTrue(self.call(15))
        subprocess.run(["xattr", "-d", "com.apple.quarantine", self.final], check=True)
        self.assertFalse(self.call(16))
        self.assertEqual(self.final.read_bytes(), b"held")

    @skipUnless(sys.platform == "darwin", "APFS names")
    def test_equivalent_names_have_one_key(self):
        def key(name):
            data = name.encode()
            out = ctypes.create_string_buffer(4096)
            n = self.host(22, data, len(data), 0, out, len(out))
            self.assertGreater(n, 0)
            return out.raw[:n]
        self.assertEqual(key("Résumé"), key("re\u0301sume\u0301"))

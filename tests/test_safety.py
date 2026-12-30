"""Tests for the F-03/F-04 filesystem guards.

Runs without Playwright or the MCP SDK: screens/safety.py is stdlib only.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from screens import safety


class FakeDownload:
    def __init__(self, payload: bytes):
        self.payload = payload

    def save_as(self, path):
        Path(path).write_bytes(self.payload)


class DownloadGuardTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._patch = mock.patch.object(safety, "ROOT", self.root)
        self._patch.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self._patch.stop()
        self._tmp.cleanup()

    def test_relative_path_inside_root_allowed(self):
        target = safety.validate_download_path("sub/out.fbx")
        self.assertEqual(target, (self.root / "sub" / "out.fbx").resolve())

    def test_absolute_path_inside_root_allowed(self):
        target = safety.validate_download_path(self.root / "out.fbx")
        self.assertEqual(target, (self.root / "out.fbx").resolve())

    def test_absolute_path_outside_root_rejected(self):
        outside = Path(self._tmp.name).parent / "outside.fbx"
        with self.assertRaises(safety.SafetyError):
            safety.validate_download_path(outside)

    def test_traversal_out_of_root_rejected(self):
        with self.assertRaises(safety.SafetyError):
            safety.validate_download_path(self.root / ".." / "evil.fbx")

    def test_existing_file_refused_when_overwrite_false(self):
        existing = self.root / "existing.fbx"
        existing.write_bytes(b"old")
        with self.assertRaises(safety.SafetyError):
            safety.validate_download_path(existing, overwrite=False)

    def test_oversize_download_leaves_nothing_behind(self):
        target = self.root / "big.fbx"
        with self.assertRaises(safety.SafetyError):
            safety.save_download(FakeDownload(b"x" * 100), target, max_bytes=10)
        self.assertFalse(target.exists())
        self.assertFalse((self.root / ".big.fbx.part").exists())

    def test_download_within_limit_is_saved(self):
        target = self.root / "ok.fbx"
        saved = safety.save_download(FakeDownload(b"abc"), target, max_bytes=10)
        self.assertEqual(saved.read_bytes(), b"abc")


class UploadGuardTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_fbx_accepted(self):
        f = self.root / "char.fbx"
        f.write_bytes(b"0755 0")
        self.assertEqual(safety.validate_upload_path(f), f)

    def test_obj_accepted_case_insensitive(self):
        f = self.root / "CHAR.OBJ"
        f.write_bytes(b"x")
        self.assertEqual(safety.validate_upload_path(f), f)

    def test_zip_rejected(self):
        f = self.root / "bundle.zip"
        f.write_bytes(b"pk")
        with self.assertRaises(safety.SafetyError):
            safety.validate_upload_path(f)

    def test_missing_file_rejected(self):
        with self.assertRaises(safety.SafetyError):
            safety.validate_upload_path(self.root / "nope.fbx")

    def test_oversize_upload_rejected(self):
        f = self.root / "big.fbx"
        f.write_bytes(b"x" * 100)
        with self.assertRaises(safety.SafetyError):
            safety.validate_upload_path(f, max_bytes=10)

    def test_upload_outside_root_still_allowed(self):
        # Uploads are extension-limited only (as agreed); downloads are root-confined.
        outside = Path(self._tmp.name).parent / "char.fbx"
        outside.write_bytes(b"x")
        self.assertEqual(safety.validate_upload_path(outside), outside)


if __name__ == "__main__":
    unittest.main()

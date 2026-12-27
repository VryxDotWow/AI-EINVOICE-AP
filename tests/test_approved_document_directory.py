from pathlib import Path
import tempfile
import unittest

from backend.ap_review import _ensure_directory_path


class ApprovedDocumentDirectoryTests(unittest.TestCase):
    def test_file_blocking_directory_is_preserved_and_directory_created(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            approved_root = root / "Approved-Documents"
            approved_root.write_text("preserve this existing file", encoding="utf-8")

            target = approved_root / "2026" / "12"
            conflicts = _ensure_directory_path(target)

            self.assertTrue(target.is_dir())
            self.assertEqual(len(conflicts), 1)
            preserved = Path(conflicts[0])
            self.assertTrue(preserved.is_file())
            self.assertEqual(
                preserved.read_text(encoding="utf-8"),
                "preserve this existing file",
            )

    def test_existing_directory_tree_is_left_unchanged(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "Approved-Documents" / "2026" / "12"
            target.mkdir(parents=True)

            conflicts = _ensure_directory_path(target)

            self.assertEqual(conflicts, [])
            self.assertTrue(target.is_dir())


if __name__ == "__main__":
    unittest.main()

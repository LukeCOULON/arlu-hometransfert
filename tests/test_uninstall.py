import tempfile
import unittest
from pathlib import Path

from uninstall import uninstall


class UninstallTests(unittest.TestCase):
    def make_project(self, root):
        (root / "setup_template.py").write_text("original template", encoding="utf-8")
        (root / "app.py").write_text("application", encoding="utf-8")
        (root / "manage_users.py").write_text("user manager", encoding="utf-8")
        (root / "start.py").write_text("launcher", encoding="utf-8")
        (root / "uninstall.py").write_text("uninstaller", encoding="utf-8")
        (root / ".env").write_text("secret", encoding="utf-8")
        (root / "templates").mkdir()
        (root / "templates" / "base.html").write_text("page", encoding="utf-8")
        (root / "data" / "drive").mkdir(parents=True)
        (root / "data" / "drive" / "file.txt").write_text("user data", encoding="utf-8")

    def test_uninstall_restores_source_and_preserves_data_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root)

            uninstall(root, remove_script=False)

            self.assertEqual((root / "setup_template.py").read_text(), "original template")
            self.assertTrue((root / "data" / "drive" / "file.txt").is_file())
            self.assertFalse((root / "app.py").exists())
            self.assertFalse((root / "manage_users.py").exists())
            self.assertFalse((root / "start.py").exists())
            self.assertTrue((root / "uninstall.py").exists())
            self.assertFalse((root / ".env").exists())
            self.assertFalse((root / "templates").exists())

    def test_purge_data_removes_user_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root)

            uninstall(root, purge_data=True, remove_script=False)

            self.assertFalse((root / "data").exists())
            self.assertTrue((root / "setup_template.py").is_file())

    def test_final_uninstall_removes_its_own_script(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root)

            uninstall(root)

            self.assertFalse((root / "uninstall.py").exists())
            self.assertTrue((root / "setup_template.py").is_file())


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from update import sync_start_version


class UpdateTests(unittest.TestCase):
    def test_version_sync_preserves_local_start_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            local = root / "local_start.py"
            upstream = root / "upstream_start.py"
            local.write_text(
                'PROJECT_VERSION = "0.1.0"\nPORT = 9090\nADMIN_USERS = ["private-admin"]\n',
                encoding="utf-8",
            )
            upstream.write_text(
                'PROJECT_VERSION = "0.2.0"\nPORT = 8080\nADMIN_USERS = []\n',
                encoding="utf-8",
            )

            backup = sync_start_version(upstream, local, root / "backup")

            self.assertIsNotNone(backup)
            updated = local.read_text(encoding="utf-8")
            self.assertIn('PROJECT_VERSION = "0.2.0"', updated)
            self.assertIn("PORT = 9090", updated)
            self.assertIn('ADMIN_USERS = ["private-admin"]', updated)
            self.assertIn('PROJECT_VERSION = "0.1.0"', backup.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

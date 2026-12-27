import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import setup as setup_module


class SetupTests(unittest.TestCase):
    def test_creates_environment_template_before_environment_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            setup_path = root / "setup.py"
            with patch.object(setup_module, "__file__", str(setup_path)):
                setup_module.create_environment_file()

            example = (root / ".env.example").read_text(encoding="utf-8")
            environment = (root / ".env").read_text(encoding="utf-8")
            self.assertIn("HOMETRANSFERT_SECRET_KEY=", example)
            self.assertIn("HOMETRANSFERT_PUBLIC_URL=", environment)
            secret = re.search(r"^HOMETRANSFERT_SECRET_KEY=(\w+)$", environment, re.MULTILINE)
            self.assertIsNotNone(secret)
            self.assertEqual(len(secret.group(1)), 64)

    def test_generates_template_without_overwriting_existing_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            setup_path = root / "setup.py"
            (root / ".env").write_text("existing configuration", encoding="utf-8")
            with patch.object(setup_module, "__file__", str(setup_path)):
                setup_module.create_environment_file()

            self.assertTrue((root / ".env.example").is_file())
            self.assertEqual(
                (root / ".env").read_text(encoding="utf-8"),
                "existing configuration",
            )


if __name__ == "__main__":
    unittest.main()

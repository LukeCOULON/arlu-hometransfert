import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manage_users


class ManageUsersTests(unittest.TestCase):
    def test_interactive_command_adds_prompted_username_to_selected_list(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            start_file = root / "start.py"
            start_file.write_text(
                '# configuration é\nADMIN_USERS = []\nWHITELIST_USERS = ["existing"] # keep comment\n',
                encoding="utf-8",
            )

            with (
                patch.object(manage_users, "ROOT", root),
                patch("sys.argv", ["manage_users.py", "add-whitelist"]),
                patch("builtins.input", return_value="new-user"),
            ):
                result = manage_users.main()

            self.assertEqual(result, 0)
            content = start_file.read_text(encoding="utf-8")
            self.assertIn("# keep comment", content)
            assignments = {
                target.id: ast.literal_eval(node.value)
                for node in ast.parse(content).body
                if isinstance(node, ast.Assign)
                for target in node.targets
                if isinstance(target, ast.Name)
            }
            self.assertEqual(assignments["ADMIN_USERS"], [])
            self.assertEqual(assignments["WHITELIST_USERS"], ["existing", "new-user"])

    def test_rejects_case_insensitive_duplicate_without_changing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            start_file = Path(directory) / "start.py"
            original = 'ADMIN_USERS = ["Alice"]\nWHITELIST_USERS = []\n'
            start_file.write_text(original, encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "figure déjà"):
                manage_users.update_user_list(start_file, "add-admin", "alice")

            self.assertEqual(start_file.read_text(encoding="utf-8"), original)

    def test_rejects_removing_unknown_user(self):
        with tempfile.TemporaryDirectory() as directory:
            start_file = Path(directory) / "start.py"
            start_file.write_text("ADMIN_USERS = []\nWHITELIST_USERS = []\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "ne figure pas"):
                manage_users.update_user_list(start_file, "remove-whitelist", "unknown")

    def test_removes_matching_name_without_changing_other_list(self):
        with tempfile.TemporaryDirectory() as directory:
            start_file = Path(directory) / "start.py"
            start_file.write_text(
                'ADMIN_USERS = ["Alice", "Bob"]\nWHITELIST_USERS = ["Bob"]\n',
                encoding="utf-8",
            )

            manage_users.update_user_list(start_file, "remove-admin", "alice")

            assignments = {
                target.id: ast.literal_eval(node.value)
                for node in ast.parse(start_file.read_text(encoding="utf-8")).body
                if isinstance(node, ast.Assign)
                for target in node.targets
                if isinstance(target, ast.Name)
            }
            self.assertEqual(assignments["ADMIN_USERS"], ["Bob"])
            self.assertEqual(assignments["WHITELIST_USERS"], ["Bob"])


if __name__ == "__main__":
    unittest.main()

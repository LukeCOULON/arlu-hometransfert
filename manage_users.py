#!/usr/bin/env python3
"""Ajoute ou retire interactivement des comptes réservés dans start.py."""

from __future__ import annotations

import argparse
import ast
import os
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ACTIONS = {
    "add-admin": ("ADMIN_USERS", "ajouté à la liste des administrateurs"),
    "remove-admin": ("ADMIN_USERS", "retiré de la liste des administrateurs"),
    "add-whitelist": ("WHITELIST_USERS", "ajouté à la whitelist"),
    "remove-whitelist": ("WHITELIST_USERS", "retiré de la whitelist"),
}


def _assignment_value(tree: ast.Module, name: str) -> ast.List:
    assignments = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    ]
    if len(assignments) != 1 or not isinstance(assignments[0].value, ast.List):
        raise ValueError(f"{name} doit être défini une seule fois comme une liste dans start.py.")
    return assignments[0].value


def update_user_list(start_file: Path, action: str, username: str) -> None:
    list_name, _ = ACTIONS[action]
    username = username.strip()
    if not 3 <= len(username) <= 32 or not username.replace("_", "").replace("-", "").isalnum():
        raise ValueError("Le nom doit contenir 3 à 32 lettres, chiffres, tirets ou tirets bas.")

    content = start_file.read_text(encoding="utf-8")
    tree = ast.parse(content, filename=str(start_file))
    value_node = _assignment_value(tree, list_name)
    try:
        users = ast.literal_eval(value_node)
    except (ValueError, TypeError) as error:
        raise ValueError(f"{list_name} doit contenir uniquement des noms entre guillemets.") from error
    if not isinstance(users, list) or not all(isinstance(user, str) for user in users):
        raise ValueError(f"{list_name} doit contenir uniquement des noms entre guillemets.")

    match = next((user for user in users if user.casefold() == username.casefold()), None)
    if action.startswith("add-"):
        if match is not None:
            raise ValueError(f"{username} figure déjà dans {list_name}.")
        users.append(username)
    else:
        if match is None:
            raise ValueError(f"{username} ne figure pas dans {list_name}.")
        users.remove(match)

    source_lines = content.splitlines(keepends=True)
    line_offsets = [0]
    for line in source_lines:
        line_offsets.append(line_offsets[-1] + len(line.encode("utf-8")))
    start = line_offsets[value_node.lineno - 1] + value_node.col_offset
    end = line_offsets[value_node.end_lineno - 1] + value_node.end_col_offset
    encoded = content.encode("utf-8")
    updated = encoded[:start] + repr(users).encode("utf-8") + encoded[end:]

    file_mode = stat.S_IMODE(start_file.stat().st_mode)
    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=start_file.parent, prefix=f".{start_file.name}.", delete=False
        ) as temporary:
            temporary_path = temporary.name
            temporary.write(updated)
        os.chmod(temporary_path, file_mode)
        os.replace(temporary_path, start_file)
    finally:
        if temporary_path is not None and os.path.exists(temporary_path):
            os.unlink(temporary_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS, help="opération et liste à modifier")
    arguments = parser.parse_args()
    list_name, result_message = ACTIONS[arguments.action]

    try:
        username = input("Nom d'utilisateur : ")
        update_user_list(ROOT / "start.py", arguments.action, username)
    except EOFError:
        print("Opération annulée : aucun nom d'utilisateur fourni.", file=sys.stderr)
        return 2
    except (OSError, SyntaxError, ValueError) as error:
        print(f"Modification impossible : {error}", file=sys.stderr)
        return 1

    print(f"{username.strip()} a été {result_message} dans start.py ({list_name}).")
    print("Ajoutez ou retirez aussi son secret dans .env, puis redémarrez le serveur.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

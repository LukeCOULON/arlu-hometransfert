#!/usr/bin/env python3
"""Supprime Hometransfer et restaure le dossier à son état initial."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PROJECT_FILES = (
    ".env",
    ".env.example",
    ".gitignore",
    "README.md",
    "app.py",
    "manage_users.py",
    "requirements.txt",
    "setup.py",
    "start.py",
    "update.py",
    "qrnativegen.py",
)
PROJECT_DIRECTORIES = (
    ".venv",
    "__pycache__",
    "docs",
    "instance",
    "logs",
    "static",
    "templates",
    "tests",
)
DATA_DIRECTORY = "data"


def remove_path(root: Path, name: str) -> None:
    """Remove one known project path without following a top-level symlink."""
    path = root / name
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def uninstall(root: Path, purge_data: bool = False, remove_script: bool = True) -> None:
    root = root.resolve()
    venv_path = (root / ".venv").resolve()
    if Path(sys.prefix).resolve() == venv_path:
        raise RuntimeError(
            "Lancez uninstall.py avec le Python système, pas avec celui de .venv."
        )
    for name in PROJECT_FILES:
        if name == "uninstall.py" and not remove_script:
            continue
        remove_path(root, name)
    for name in PROJECT_DIRECTORIES:
        remove_path(root, name)
    if purge_data:
        remove_path(root, DATA_DIRECTORY)
    else:
        data_path = root / DATA_DIRECTORY
        if data_path.is_dir() and not data_path.is_symlink() and not any(data_path.iterdir()):
            data_path.rmdir()
    if remove_script:
        remove_path(root, "uninstall.py")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--purge-data",
        action="store_true",
        help="Effacer aussi les comptes, transferts et fichiers du drive dans data/.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirmer sans invite interactive. Requis dans un terminal non interactif.",
    )
    arguments = parser.parse_args()
    root = Path(__file__).resolve().parent

    if arguments.yes:
        if not sys.stdin.isatty() and not arguments.purge_data:
            print(
                "En mode non interactif, ajoutez --purge-data pour confirmer "
                "explicitement l’effacement complet.",
                file=sys.stderr,
            )
            return 2
    elif not sys.stdin.isatty():
        print("Confirmation requise. Relancez avec --yes.", file=sys.stderr)
        return 2
    else:
        print("Cette opération supprimera Hometransfer et son environnement Python.")
        print("Le fichier setup_template.py sera conservé.")
        if arguments.purge_data:
            print("ATTENTION : les comptes, transferts et fichiers du drive seront aussi effacés.")
        else:
            print("Les données du dossier data/ seront conservées.")
        try:
            confirmation = input("Pour continuer, saisissez DESINSTALLER : ")
        except EOFError:
            print("Désinstallation annulée.", file=sys.stderr)
            return 2
        if confirmation != "DESINSTALLER":
            print("Désinstallation annulée.")
            return 2

    try:
        uninstall(root, purge_data=arguments.purge_data)
    except OSError as error:
        print(f"Désinstallation incomplète : {error}", file=sys.stderr)
        return 1
    except RuntimeError as error:
        print(f"Désinstallation impossible : {error}", file=sys.stderr)
        return 1

    if arguments.purge_data:
        print("Hometransfer et ses données ont été supprimés.")
    else:
        print("Hometransfer a été supprimé. Le dossier data/ a été conservé.")
    print("setup_template.py a été conservé.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

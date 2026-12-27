#!/usr/bin/env python3
# ============================================================
# CONFIGURATION DU PROJET — modifiez ces valeurs avant lancement
# ============================================================

PROJECT_VERSION = "0.1.0"
HOST = "0.0.0.0"
PORT = 8080

# Noms des comptes privilégiés et des utilisateurs sans limites.
# Les secrets correspondants sont lus dans le fichier .env.
ADMIN_USERS = []
WHITELIST_USERS = []

# Autoriser l'affichage sur l'accueil des transferts whitelistés
# que leur propriétaire a marqués comme publics.
SHOW_WHITELISTED_FILES_ON_HOME = True

# ============================================================
# Démarrage
# ============================================================

from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parent
VENV_PYTHON = ROOT / ".venv" / (
    "Scripts/python.exe" if os.name == "nt" else "bin/python"
)
if not VENV_PYTHON.is_file():
    raise SystemExit("Environnement absent. Lancez d’abord : python setup.py")
if Path(sys.executable).resolve() != VENV_PYTHON.resolve():
    os.execv(
        str(VENV_PYTHON),
        [str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]],
    )

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from app import create_app

app = create_app(
    root=ROOT,
    version=PROJECT_VERSION,
    admin_users=ADMIN_USERS,
    whitelist_users=WHITELIST_USERS,
    show_whitelisted_files=SHOW_WHITELISTED_FILES_ON_HOME,
)


if __name__ == "__main__":
    app.run(host=HOST, port=PORT, debug=False, threaded=True)

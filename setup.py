#!/usr/bin/env python3
"""Configure la template d'installation ARLU pour Hometransfer."""

from pathlib import Path
import os
import secrets

import setup_template as installer

ENVIRONMENT_TEMPLATE = """# Générer une clé aléatoire avec : python -c "import secrets; print(secrets.token_hex(32))"
HOMETRANSFERT_SECRET_KEY=

# Secrets des comptes dont les noms figurent dans ADMIN_USERS / WHITELIST_USERS
# dans start.py. Format : nom=secret,nom2=secret2
HOMETRANSFERT_ADMIN_PASSWORDS=
HOMETRANSFERT_WHITELIST_PASSWORDS=

# URL publique utilisée pour générer les QR codes, sans slash final.
# Exemple : HOMETRANSFERT_PUBLIC_URL=https://transfert.exemple.fr
HOMETRANSFERT_PUBLIC_URL=
"""

installer.PROJECT_NAME = "Hometransfer by ARLU"
installer.PROJECT_VERSION = "0.1.0"
installer.PROJECT_DESCRIPTION = "Transferts de fichiers privés, simples et hébergés chez vous."
installer.ARLU_NAME = "ARLU HOMETRANSFER"
installer.ARLU_TAGLINE = "INSTALLATION AUTOMATIQUE"
installer.ARLU_GITHUB_URL = "https://github.com/lukecoulon/arlu-hometransfert"
installer.REQUIREMENTS_FILE = "requirements.txt"
installer.ENABLED_PAGES = [
    "INITIALIZATION",
    "ENVIRONMENT",
    "DEPENDENCIES",
    "DIRECTORIES",
    "CONFIGURATION",
    "DATABASE",
    "ASSETS",
    "VERIFICATION",
    "LAUNCH",
    "SUMMARY",
]
installer.PROJECT_DIRECTORIES = [
    "data",
    "data/uploads",
    "data/drive",
    "logs",
    "instance",
]


def create_environment_file():
    project_root = Path(__file__).resolve().parent
    example = project_root / ".env.example"
    if not example.exists():
        example.write_text(ENVIRONMENT_TEMPLATE, encoding="utf-8")

    destination = project_root / ".env"
    if destination.exists():
        installer.log("Existing .env preserved.", "WARNING")
        return
    content = example.read_text(encoding="utf-8")
    content = content.replace(
        "HOMETRANSFERT_SECRET_KEY=",
        f"HOMETRANSFERT_SECRET_KEY={secrets.token_hex(32)}",
        1,
    )
    destination.write_text(content, encoding="utf-8")
    installer.log("Fichier .env créé avec une clé secrète aléatoire.", "SUCCESS")


def download_qr_generator():
    """Install the requested, dependency-free ARLU QR generator."""
    import urllib.error
    import urllib.request

    source = (
        "https://raw.githubusercontent.com/LukeCOULON/"
        "native_qrcode_pygenerator/"
        "f35940ac035e7be25690d3535461f95c85bfb1c4/qrnativegen.py"
    )
    destination = Path(__file__).resolve().parent / "qrnativegen.py"
    try:
        with urllib.request.urlopen(source, timeout=20) as response:
            content = response.read(250_001)
    except (OSError, urllib.error.URLError) as error:
        raise RuntimeError(f"Impossible de télécharger le générateur QR : {error}") from error
    if len(content) > 250_000:
        raise RuntimeError("Le fichier du générateur QR dépasse la taille attendue.")
    compile(content, str(destination), "exec")
    temporary = destination.with_suffix(".py.tmp")
    temporary.write_bytes(content)
    temporary.replace(destination)
    installer.log("Générateur QR natif installé.", "SUCCESS")


def initialize_database():
    python_path = installer.get_venv_python()
    installer.run_silent(
        [str(python_path), str(Path(__file__).resolve().parent / "app.py"), "--init-db"],
        "Initializing Hometransfer database",
    )


def show_launch_information():
    installer.log("Installation terminée. Configurez .env puis lancez : python start.py", "INFO")


def restart_inside_configured_environment():
    python_path = installer.get_venv_python()
    os.environ["ARLU_START_TIME"] = str(installer.START_TIME)
    os.environ["ARLU_LOG_FILE"] = str(installer.LOG_FILE)
    installer.write_log("[INFO] Restarting configured installer inside .venv.")
    os.execv(
        str(python_path),
        [str(python_path), str(Path(__file__).resolve()), "--internal"],
    )


installer.download_project_assets = download_qr_generator
installer.initialize_project_database = initialize_database
installer.show_launch_information = show_launch_information
installer.create_project_configuration = create_environment_file
installer.restart_inside_environment = restart_inside_configured_environment
installer.PAGES["CONFIGURATION"] = [
    ("Creating secure environment configuration", create_environment_file)
]
installer.PAGES["ASSETS"] = [("Installing native QR generator", download_qr_generator)]
installer.PAGES["DATABASE"] = [("Initializing application database", initialize_database)]
installer.PAGES["LAUNCH"] = [("Displaying launch instructions", show_launch_information)]


if __name__ == "__main__":
    installer.main()

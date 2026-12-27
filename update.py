#!/usr/bin/env python3
"""Met à jour Hometransfer depuis son dépôt GitHub en préservant les données."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
REPOSITORY = "lukecoulon/arlu-hometransfert"
PRESERVED_PATHS = {
    ".env",
    "start.py",
    "setup_template.py",
    "data",
    "logs",
    "instance",
    ".venv",
    "__pycache__",
}
REQUIRED_FILES = {"app.py", "requirements.txt", "setup.py", "start.py", "uninstall.py"}
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
VERSION_PATTERN = re.compile(
    r'(?m)^PROJECT_VERSION\s*=\s*["\']([A-Za-z0-9.+-]{1,40})["\']\s*$'
)


def github_request(url: str):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Hometransfer-ARLU-Updater"},
    )
    return urllib.request.urlopen(request, timeout=30)


def preserved(relative: PurePosixPath) -> bool:
    return any(part in PRESERVED_PATHS for part in relative.parts)


def sync_start_version(upstream_start: Path, local_start: Path, backup_root: Path) -> Path | None:
    upstream_text = upstream_start.read_text(encoding="utf-8")
    local_text = local_start.read_text(encoding="utf-8")
    upstream_match = VERSION_PATTERN.search(upstream_text)
    local_match = VERSION_PATTERN.search(local_text)
    if upstream_match is None or local_match is None:
        raise RuntimeError("PROJECT_VERSION manque dans le start.py local ou distant.")
    version = upstream_match.group(1)
    if local_match.group(1) == version:
        return None
    updated_text, replacements = VERSION_PATTERN.subn(
        f'PROJECT_VERSION = "{version}"',
        local_text,
        count=1,
    )
    if replacements != 1:
        raise RuntimeError("Impossible de mettre à jour la version dans start.py.")
    backup = backup_root / "start.py"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(local_start, backup)
    temporary = local_start.with_name(local_start.name + ".update-tmp")
    temporary.write_text(updated_text, encoding="utf-8")
    os.replace(temporary, local_start)
    return backup


def update(repository: str) -> None:
    metadata_url = f"https://api.github.com/repos/{repository}"
    try:
        with github_request(metadata_url) as response:
            metadata = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise RuntimeError(
                f"Le dépôt GitHub {repository} est introuvable ou privé. "
                "Vérifiez son nom et ses droits d’accès."
            ) from error
        raise RuntimeError(f"GitHub a refusé la vérification du dépôt : HTTP {error.code}.") from error
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Impossible de lire les informations du dépôt : {error}") from error

    branch = metadata.get("default_branch")
    if not branch:
        raise RuntimeError("GitHub n’a pas indiqué de branche par défaut pour ce dépôt.")
    archive_url = f"https://codeload.github.com/{repository}/zip/refs/heads/{branch}"
    with tempfile.TemporaryDirectory(prefix="hometransfert-update-", dir=ROOT) as temporary:
        temp_root = Path(temporary)
        archive_path = temp_root / "source.zip"
        try:
            with github_request(archive_url) as response, archive_path.open("wb") as archive:
                total = 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_ARCHIVE_BYTES:
                        raise RuntimeError("L’archive GitHub dépasse la taille maximale de 50 Mo.")
                    archive.write(chunk)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise RuntimeError(
                    f"Le dépôt {repository} ne contient pas encore d’archive de branche publiée."
                ) from error
            raise RuntimeError(f"Impossible de télécharger l’archive GitHub : HTTP {error.code}.") from error

        extracted_root = temp_root / "extracted"
        extracted_root.mkdir()
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            if not members:
                raise RuntimeError("L’archive GitHub est vide.")
            for member in members:
                path = PurePosixPath(member.filename)
                if path.is_absolute() or ".." in path.parts:
                    raise RuntimeError("L’archive contient un chemin de fichier invalide.")
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise RuntimeError("L’archive contient un lien symbolique non pris en charge.")
            archive.extractall(extracted_root)

        project_roots = [path for path in extracted_root.iterdir() if path.is_dir()]
        if len(project_roots) != 1:
            raise RuntimeError("La structure de l’archive GitHub n’est pas reconnue.")
        source_root = project_roots[0]
        missing = REQUIRED_FILES - {path.name for path in source_root.iterdir()}
        if missing:
            raise RuntimeError(f"L’archive ne contient pas les fichiers requis : {', '.join(sorted(missing))}")

        files_to_update: list[tuple[Path, Path, Path | None]] = []
        for source in source_root.rglob("*"):
            if not source.is_file():
                continue
            relative = PurePosixPath(source.relative_to(source_root).as_posix())
            if preserved(relative):
                continue
            destination = ROOT.joinpath(*relative.parts)
            backup = temp_root / "backup" / Path(*relative.parts) if destination.exists() else None
            files_to_update.append((source, destination, backup))

        applied: list[tuple[Path, Path | None]] = []
        try:
            for source, destination, backup in files_to_update:
                destination.parent.mkdir(parents=True, exist_ok=True)
                if backup is not None:
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(destination, backup)
                temporary_destination = destination.with_name(destination.name + ".update-tmp")
                shutil.copy2(source, temporary_destination)
                os.replace(temporary_destination, destination)
                applied.append((destination, backup))

            version_backup = sync_start_version(
                source_root / "start.py",
                ROOT / "start.py",
                temp_root / "backup",
            )
            if version_backup is not None:
                applied.append((ROOT / "start.py", version_backup))

            venv_python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            if venv_python.exists():
                result = subprocess.run(
                    [str(venv_python), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")],
                    cwd=ROOT,
                    check=False,
                )
                if result.returncode:
                    raise RuntimeError("La mise à jour des dépendances a échoué.")
        except BaseException:
            for destination, backup in reversed(applied):
                if backup is not None and backup.exists():
                    shutil.copy2(backup, destination)
                else:
                    destination.unlink(missing_ok=True)
            raise

    print(f"Mise à jour depuis {repository} terminée.")
    print("Les fichiers de données, .env, start.py et l’environnement Python ont été conservés.")
    print("Relancez l’application avec : python start.py")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=REPOSITORY, help="Dépôt GitHub owner/repository.")
    arguments = parser.parse_args()
    try:
        update(arguments.repo)
    except (RuntimeError, OSError, zipfile.BadZipFile) as error:
        print(f"Échec de la mise à jour : {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

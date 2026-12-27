#!/usr/bin/env python3
"""Application web locale Hometransfer by ARLU."""

from __future__ import annotations

import hmac
import importlib.util
import mimetypes
import os
import secrets
import sqlite3
import sys
import tempfile
import textwrap
import warnings
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Callable
from uuid import uuid4

from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError
from flask import (
    Flask,
    abort,
    flash,
    g,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

GUEST_UPLOAD_LIMIT = 50 * 1024 * 1024
USER_UPLOAD_LIMIT = 150 * 1024 * 1024
USER_DRIVE_LIMIT = 10 * 1024 * 1024 * 1024
GUEST_LIFETIME = timedelta(hours=2)
USER_LIFETIME = timedelta(days=2)
MAX_FILENAME_LENGTH = 180

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    owner_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL UNIQUE,
    size INTEGER NOT NULL CHECK (size >= 0),
    kind TEXT NOT NULL CHECK (kind IN ('transfer', 'drive')),
    created_at TEXT NOT NULL,
    expires_at TEXT,
    share_token TEXT UNIQUE,
    listed INTEGER NOT NULL DEFAULT 0,
    CHECK (kind != 'drive' OR owner_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS files_expiry_idx ON files(expires_at);
CREATE INDEX IF NOT EXISTS files_owner_idx ON files(owner_id, kind);
CREATE TABLE IF NOT EXISTS traffic_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    bytes INTEGER NOT NULL CHECK (bytes >= 0)
);
CREATE INDEX IF NOT EXISTS traffic_date_idx ON traffic_events(occurred_at);
"""


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def format_bytes(size: int) -> str:
    units = ("o", "Ko", "Mo", "Go", "To")
    amount = float(size)
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            return f"{amount:.1f} {unit}" if unit != "o" else f"{size} o"
        amount /= 1024
    return f"{amount:.1f} To"


class User(UserMixin):
    def __init__(self, user_id: int, username: str, password_hash: str):
        self.id = user_id
        self.username = username
        self.password_hash = password_hash


def configured_passwords(setting: str) -> dict[str, str]:
    """Parse `username=secret` entries without accepting malformed values."""
    raw_value = os.environ.get(setting, "")
    passwords: dict[str, str] = {}
    for entry in raw_value.split(","):
        if not entry.strip():
            continue
        username, separator, password = entry.partition("=")
        if not separator or not username.strip() or not password:
            raise RuntimeError(f"Entrée invalide dans {setting}. Format attendu : nom=secret.")
        passwords[username.strip().casefold()] = password
    return passwords


def create_app(
    root: Path | None = None,
    version: str = "0.1.0",
    admin_users: list[str] | None = None,
    whitelist_users: list[str] | None = None,
    show_whitelisted_files: bool = True,
    testing: bool = False,
) -> Flask:
    root = Path(root or Path(__file__).resolve().parent)
    load_dotenv(root / ".env")
    data_dir = root / "data"
    upload_dir = data_dir / "uploads"
    drive_dir = data_dir / "drive"
    instance_dir = root / "instance"
    preview_dir = instance_dir / "previews"
    for directory in (data_dir, upload_dir, drive_dir, instance_dir, preview_dir):
        directory.mkdir(parents=True, exist_ok=True)

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("HOMETRANSFERT_SECRET_KEY", ""),
        DATABASE=str(data_dir / "hometransfert.sqlite3"),
        UPLOAD_DIR=str(upload_dir),
        DRIVE_DIR=str(drive_dir),
        INSTANCE_DIR=str(instance_dir),
        PREVIEW_DIR=str(preview_dir),
        VERSION=version,
        ADMIN_USERS={name.strip().casefold() for name in (admin_users or [])},
        WHITELIST_USERS={name.strip().casefold() for name in (whitelist_users or [])},
        ADMIN_PASSWORDS=configured_passwords("HOMETRANSFERT_ADMIN_PASSWORDS"),
        WHITELIST_PASSWORDS=configured_passwords("HOMETRANSFERT_WHITELIST_PASSWORDS"),
        SHOW_WHITELISTED_FILES=show_whitelisted_files,
        TESTING=testing,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("HOMETRANSFERT_COOKIE_SECURE") == "1",
    )
    if testing and not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = "test-only-secret-key"
    if app.config["SECRET_KEY"] in {
        "",
        "changez-cette-cle-avant-de-mettre-en-ligne",
    }:
        raise RuntimeError(
            "HOMETRANSFERT_SECRET_KEY est absent. Lancez setup.py ou configurez le fichier .env."
        )

    login_manager = LoginManager()
    login_manager.login_view = "login"
    login_manager.login_message = "Connectez-vous pour accéder à cet espace."
    login_manager.login_message_category = "info"
    login_manager.init_app(app)

    def db() -> sqlite3.Connection:
        if "db" not in g:
            connection = sqlite3.connect(app.config["DATABASE"])
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            g.db = connection
        return g.db

    @app.teardown_appcontext
    def close_db(_error: BaseException | None = None) -> None:
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    def init_db() -> None:
        connection = sqlite3.connect(app.config["DATABASE"])
        try:
            connection.executescript(SCHEMA)
            connection.commit()
        finally:
            connection.close()

    def cleanup_expired() -> None:
        now = utc_now().isoformat()
        expired = db().execute(
            "SELECT id, stored_name, kind, share_token FROM files "
            "WHERE expires_at IS NOT NULL AND expires_at <= ?",
            (now,),
        ).fetchall()
        for row in expired:
            directory = app.config["DRIVE_DIR"] if row["kind"] == "drive" else app.config["UPLOAD_DIR"]
            try:
                (Path(directory) / row["stored_name"]).unlink(missing_ok=True)
                if row["share_token"]:
                    (
                        Path(app.config["PREVIEW_DIR"])
                        / f"{row['share_token']}.jpg"
                    ).unlink(missing_ok=True)
            except OSError:
                app.logger.exception("Impossible de supprimer le fichier expiré %s", row["id"])
                continue
            db().execute("DELETE FROM files WHERE id = ?", (row["id"],))
        if expired:
            db().commit()

    @app.before_request
    def prepare_request() -> None:
        if request.method == "POST":
            limit = 128 * 1024
            if request.endpoint in {"upload_transfer", "upload_drive"}:
                if request.endpoint == "upload_drive" and current_user.is_authenticated:
                    if is_whitelisted(current_user.username):
                        limit = None
                    else:
                        used = db().execute(
                            "SELECT COALESCE(SUM(size), 0) AS used FROM files "
                            "WHERE owner_id = ? AND kind = 'drive'",
                            (current_user.id,),
                        ).fetchone()["used"]
                        limit = max(0, USER_DRIVE_LIMIT - used) + 1024 * 1024
                elif current_user.is_authenticated and is_whitelisted(current_user.username):
                    limit = None
                else:
                    limit = (
                        GUEST_UPLOAD_LIMIT
                        if not current_user.is_authenticated
                        else USER_UPLOAD_LIMIT
                    ) + 1024 * 1024
            request.max_content_length = limit

            submitted = request.form.get("csrf_token", "")
            expected = session.get("_csrf_token", "")
            if not expected or not hmac.compare_digest(submitted, expected):
                abort(400, description="Jeton de sécurité invalide. Rechargez la page.")
        if request.endpoint not in {"static", None}:
            cleanup_expired()

    @app.context_processor
    def inject_template_values() -> dict[str, object]:
        return {
            "csrf_token": csrf_token,
            "format_bytes": format_bytes,
            "is_admin": current_user.is_authenticated and is_admin(current_user.username),
            "is_whitelisted": (
                current_user.is_authenticated and is_whitelisted(current_user.username)
            ),
            "project_version": app.config["VERSION"],
        }

    def csrf_token() -> str:
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_urlsafe(32)
        return session["_csrf_token"]

    def is_admin(username: str) -> bool:
        return username.casefold() in app.config["ADMIN_USERS"]

    def is_whitelisted(username: str) -> bool:
        return username.casefold() in app.config["WHITELIST_USERS"]

    def password_for(setting: str, username: str) -> str | None:
        password_map = (
            app.config["ADMIN_PASSWORDS"]
            if setting == "HOMETRANSFERT_ADMIN_PASSWORDS"
            else app.config["WHITELIST_PASSWORDS"]
        )
        return password_map.get(username.casefold())

    @login_manager.user_loader
    def load_user(user_id: str) -> User | None:
        row = db().execute(
            "SELECT id, username, password_hash FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            return None
        return User(row["id"], row["username"], row["password_hash"])

    def record_traffic(direction: str, size: int) -> None:
        db().execute(
            "INSERT INTO traffic_events (occurred_at, direction, bytes) VALUES (?, ?, ?)",
            (utc_now().isoformat(), direction, size),
        )
        db().commit()

    def file_path(row: sqlite3.Row) -> Path:
        directory = app.config["DRIVE_DIR"] if row["kind"] == "drive" else app.config["UPLOAD_DIR"]
        return Path(directory) / row["stored_name"]

    def public_url(endpoint: str, **values: str) -> str:
        path = url_for(endpoint, **values)
        base_url = os.environ.get("HOMETRANSFERT_PUBLIC_URL", "").rstrip("/")
        return f"{base_url}{path}" if base_url else url_for(endpoint, _external=True, **values)

    def make_file_card(row: sqlite3.Row) -> Image.Image:
        card = Image.new("RGB", (1200, 630), "#ffffff")
        draw = ImageDraw.Draw(card)
        draw.rectangle((40, 40, 1160, 590), outline="#dedede", width=2)
        try:
            label_font = ImageFont.truetype("DejaVuSans.ttf", 18)
            title_font = ImageFont.truetype("DejaVuSans.ttf", 38)
            detail_font = ImageFont.truetype("DejaVuSans.ttf", 22)
        except OSError:
            label_font = title_font = detail_font = ImageFont.load_default()
        draw.text((88, 98), "ARLU  /  HOMETRANSFER", fill="#717171", font=label_font)
        title_lines = (
            textwrap.wrap(row["original_name"], width=34, break_long_words=True)[:3]
            or ["Fichier partagé"]
        )
        for index, line in enumerate(title_lines):
            draw.text((88, 220 + index * 58), line, fill="#171717", font=title_font)
        draw.text((88, 445), format_bytes(row["size"]), fill="#717171", font=detail_font)
        draw.line((88, 500, 1112, 500), fill="#dedede", width=2)
        draw.text((88, 530), "OUVRIR LE LIEN POUR TELECHARGER", fill="#717171", font=label_font)
        return card

    def create_social_preview(row: sqlite3.Row) -> Path:
        preview_path = Path(app.config["PREVIEW_DIR"]) / f"{row['share_token']}.jpg"
        if preview_path.is_file():
            return preview_path

        original_path = file_path(row)
        if not original_path.is_file():
            abort(404)

        preview: Image.Image
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(original_path) as source:
                    source.seek(0)
                    oriented = ImageOps.exif_transpose(source)
                    if "A" in oriented.getbands() or "transparency" in source.info:
                        rgba = oriented.convert("RGBA")
                        preview = Image.new("RGB", rgba.size, "#ffffff")
                        preview.paste(rgba, mask=rgba.getchannel("A"))
                    else:
                        preview = oriented.convert("RGB")
            preview.thumbnail((1200, 630), Image.Resampling.LANCZOS)
            framed_preview = Image.new("RGB", (1200, 630), "#ffffff")
            framed_preview.paste(
                preview,
                ((1200 - preview.width) // 2, (630 - preview.height) // 2),
            )
            preview.close()
            preview = framed_preview
        except (
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
            OSError,
            UnidentifiedImageError,
        ):
            preview = make_file_card(row)

        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".jpg",
                prefix=f"{row['share_token']}.",
                dir=app.config["PREVIEW_DIR"],
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
            preview.save(temporary_path, format="JPEG", quality=46, optimize=True)
            temporary_path.replace(preview_path)
        finally:
            preview.close()
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        return preview_path

    def get_shared_file(token: str) -> sqlite3.Row:
        row = db().execute(
            "SELECT files.*, users.username AS owner_name "
            "FROM files LEFT JOIN users ON users.id = files.owner_id "
            "WHERE files.share_token = ?",
            (token,),
        ).fetchone()
        if row is None:
            abort(404)
        if row["expires_at"] and parse_datetime(row["expires_at"]) <= utc_now():
            abort(404)
        return row

    def save_uploaded_file(file_storage, max_bytes: int | None, directory: str) -> tuple[str, int]:
        stored_name = uuid4().hex
        destination = Path(directory) / stored_name
        size = 0
        try:
            with destination.open("xb") as output:
                while True:
                    chunk = file_storage.stream.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if max_bytes is not None and size > max_bytes:
                        raise ValueError("Le fichier dépasse la taille autorisée.")
                    output.write(chunk)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
        return stored_name, size

    def safe_original_name(filename: str | None) -> str:
        cleaned = secure_filename(filename or "")[:MAX_FILENAME_LENGTH]
        return cleaned or "fichier-sans-nom"

    def owned_file(file_id: str, kind: str) -> sqlite3.Row:
        row = db().execute(
            "SELECT * FROM files WHERE id = ? AND owner_id = ? AND kind = ?",
            (file_id, current_user.id, kind),
        ).fetchone()
        if row is None:
            abort(404)
        return row

    def admin_required(view: Callable):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if not is_admin(current_user.username):
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    @app.errorhandler(413)
    def request_too_large(_error):
        message = (
            "Ce fichier dépasserait l’espace drive disponible."
            if request.endpoint == "upload_drive"
            else "La taille maximale autorisée pour ce transfert est dépassée."
        )
        flash(message, "error")
        return redirect(request.referrer or url_for("index"))

    @app.route("/")
    def index():
        listed_files = []
        if app.config["SHOW_WHITELISTED_FILES"]:
            rows = db().execute(
                "SELECT files.*, users.username AS owner_name FROM files "
                "JOIN users ON users.id = files.owner_id "
                "WHERE files.kind = 'transfer' AND files.listed = 1 "
                "ORDER BY files.created_at DESC LIMIT 30"
            ).fetchall()
            listed_files = [
                row
                for row in rows
                if is_whitelisted(row["owner_name"])
                and (not row["expires_at"] or parse_datetime(row["expires_at"]) > utc_now())
            ]
        return render_template("index.html", listed_files=listed_files)

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if not 3 <= len(username) <= 32 or not username.replace("_", "").replace("-", "").isalnum():
                flash("Le nom doit faire 3 à 32 caractères (lettres, chiffres, _ ou -).", "error")
                return render_template("auth.html", mode="signup")
            if len(password) < 12:
                flash("Choisissez un mot de passe d’au moins 12 caractères.", "error")
                return render_template("auth.html", mode="signup")

            reserved_admin = username.casefold() in app.config["ADMIN_USERS"]
            reserved_whitelist = username.casefold() in app.config["WHITELIST_USERS"]
            if reserved_admin or reserved_whitelist:
                setting = (
                    "HOMETRANSFERT_ADMIN_PASSWORDS"
                    if reserved_admin
                    else "HOMETRANSFERT_WHITELIST_PASSWORDS"
                )
                configured = password_for(setting, username)
                if configured is None or not hmac.compare_digest(password, configured):
                    label = "administrateur" if reserved_admin else "whitelisté"
                    flash(f"Ce nom est réservé. Le secret {label} est requis.", "error")
                    return render_template("auth.html", mode="signup")

            try:
                cursor = db().execute(
                    "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                    (username, generate_password_hash(password), utc_now().isoformat()),
                )
                db().commit()
            except sqlite3.IntegrityError:
                db().rollback()
                flash("Ce nom d’utilisateur est déjà utilisé.", "error")
                return render_template("auth.html", mode="signup")
            login_user(User(cursor.lastrowid, username, ""))
            return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="signup")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            row = db().execute(
                "SELECT id, username, password_hash FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            if row is None or not check_password_hash(row["password_hash"], password):
                flash("Nom d’utilisateur ou mot de passe incorrect.", "error")
                return render_template("auth.html", mode="login")
            login_user(User(row["id"], row["username"], row["password_hash"]))
            return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="login")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        logout_user()
        session.clear()
        return redirect(url_for("index"))

    @app.route("/upload", methods=["POST"])
    def upload_transfer():
        file_storage = request.files.get("file")
        if file_storage is None or not file_storage.filename:
            flash("Choisissez un fichier avant de lancer le transfert.", "error")
            return redirect(url_for("index"))
        username = current_user.username if current_user.is_authenticated else None
        whitelisted = bool(username and is_whitelisted(username))
        if not whitelisted and file_storage.content_length and file_storage.content_length > (
            USER_UPLOAD_LIMIT if username else GUEST_UPLOAD_LIMIT
        ):
            flash("La taille maximale autorisée pour ce transfert est dépassée.", "error")
            return redirect(url_for("index"))
        max_size = None if whitelisted else USER_UPLOAD_LIMIT if username else GUEST_UPLOAD_LIMIT
        try:
            stored_name, size = save_uploaded_file(file_storage, max_size, app.config["UPLOAD_DIR"])
        except ValueError:
            flash("La taille maximale autorisée pour ce transfert est dépassée.", "error")
            return redirect(url_for("index"))
        now = utc_now()
        expiry = None if whitelisted else now + (USER_LIFETIME if username else GUEST_LIFETIME)
        token = secrets.token_urlsafe(24)
        file_id = uuid4().hex
        try:
            db().execute(
                "INSERT INTO files "
                "(id, owner_id, original_name, stored_name, size, kind, created_at, expires_at, share_token) "
                "VALUES (?, ?, ?, ?, ?, 'transfer', ?, ?, ?)",
                (
                    file_id,
                    current_user.id if username else None,
                    safe_original_name(file_storage.filename),
                    stored_name,
                    size,
                    now.isoformat(),
                    expiry.isoformat() if expiry else None,
                    token,
                ),
            )
            db().execute(
                "INSERT INTO traffic_events (occurred_at, direction, bytes) VALUES (?, 'in', ?)",
                (now.isoformat(), size),
            )
            db().commit()
        except BaseException:
            db().rollback()
            (Path(app.config["UPLOAD_DIR"]) / stored_name).unlink(missing_ok=True)
            raise
        return redirect(url_for("share_file", token=token))

    @app.route("/f/<token>")
    def share_file(token: str):
        row = get_shared_file(token)
        return render_template(
            "share.html",
            file=row,
            download_url=url_for("download_file", token=token),
            share_url=public_url("share_file", token=token),
            preview_url=public_url("preview_file", token=token),
        )

    @app.route("/f/<token>/preview.jpg")
    def preview_file(token: str):
        row = get_shared_file(token)
        path = create_social_preview(row)
        response = send_file(path, mimetype="image/jpeg", conditional=True)
        response.headers["Cache-Control"] = "public, max-age=3600"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.route("/f/<token>/download")
    def download_file(token: str):
        row = get_shared_file(token)
        path = file_path(row)
        if not path.is_file():
            abort(404)
        response = send_file(
            path,
            as_attachment=True,
            download_name=row["original_name"],
            mimetype=mimetypes.guess_type(row["original_name"])[0]
            or "application/octet-stream",
            conditional=True,
            max_age=0,
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.method == "GET" and response.status_code in {200, 206}:
            record_traffic("out", int(response.headers.get("Content-Length", 0)))
        return response

    @app.route("/f/<token>/qr.png")
    def qr_code(token: str):
        get_shared_file(token)
        generator_path = Path(app.root_path) / "qrnativegen.py"
        if not generator_path.is_file():
            abort(503, description="Le générateur QR n’est pas installé. Relancez setup.py.")
        spec = importlib.util.spec_from_file_location("hometransfert_qr", generator_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("Impossible de charger le générateur QR local.")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        target = public_url("share_file", token=token)
        try:
            qr = module.QRCode(target)
        except ValueError as error:
            abort(422, description=str(error))
        descriptor, temporary_name = tempfile.mkstemp(
            suffix=".png",
            dir=app.config["INSTANCE_DIR"],
        )
        os.close(descriptor)
        temporary_path = Path(temporary_name)
        try:
            qr.save_png(str(temporary_path), scale=8)
            image = temporary_path.read_bytes()
        finally:
            temporary_path.unlink(missing_ok=True)
        response = make_response(image)
        response.headers["Content-Type"] = "image/png"
        response.headers["Content-Disposition"] = 'inline; filename="hometransfert-qr.png"'
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/dashboard")
    @login_required
    def dashboard():
        rows = db().execute(
            "SELECT * FROM files WHERE owner_id = ? ORDER BY created_at DESC",
            (current_user.id,),
        ).fetchall()
        return render_template("dashboard.html", files=rows)

    @app.route("/drive/upload", methods=["POST"])
    @login_required
    def upload_drive():
        file_storage = request.files.get("file")
        if file_storage is None or not file_storage.filename:
            flash("Choisissez un fichier avant de l’ajouter au drive.", "error")
            return redirect(url_for("dashboard"))
        whitelisted = is_whitelisted(current_user.username)
        connection = db()
        connection.execute("BEGIN IMMEDIATE")
        stored_name = None
        try:
            used = connection.execute(
                "SELECT COALESCE(SUM(size), 0) AS used FROM files "
                "WHERE owner_id = ? AND kind = 'drive'",
                (current_user.id,),
            ).fetchone()["used"]
            max_size = None if whitelisted else max(0, USER_DRIVE_LIMIT - used)
            if max_size == 0:
                connection.rollback()
                flash("Votre espace drive de 10 Go est plein.", "error")
                return redirect(url_for("dashboard"))
            stored_name, size = save_uploaded_file(file_storage, max_size, app.config["DRIVE_DIR"])
            now = utc_now()
            connection.execute(
                "INSERT INTO files "
                "(id, owner_id, original_name, stored_name, size, kind, created_at, share_token) "
                "VALUES (?, ?, ?, ?, ?, 'drive', ?, NULL)",
                (
                    uuid4().hex,
                    current_user.id,
                    safe_original_name(file_storage.filename),
                    stored_name,
                    size,
                    now.isoformat(),
                ),
            )
            connection.execute(
                "INSERT INTO traffic_events (occurred_at, direction, bytes) VALUES (?, 'in', ?)",
                (now.isoformat(), size),
            )
            connection.commit()
        except ValueError:
            connection.rollback()
            if stored_name is not None:
                (Path(app.config["DRIVE_DIR"]) / stored_name).unlink(missing_ok=True)
            flash("Ce fichier dépasserait l’espace drive disponible.", "error")
            return redirect(url_for("dashboard"))
        except BaseException:
            connection.rollback()
            if stored_name is not None:
                (Path(app.config["DRIVE_DIR"]) / stored_name).unlink(missing_ok=True)
            raise
        flash("Fichier ajouté au drive.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/drive/<file_id>/share", methods=["POST"])
    @login_required
    def toggle_drive_share(file_id: str):
        row = owned_file(file_id, "drive")
        token = None if row["share_token"] else secrets.token_urlsafe(24)
        db().execute("UPDATE files SET share_token = ? WHERE id = ?", (token, file_id))
        db().commit()
        if token is None and row["share_token"]:
            (
                Path(app.config["PREVIEW_DIR"])
                / f"{row['share_token']}.jpg"
            ).unlink(missing_ok=True)
        flash("Lien de partage désactivé." if token is None else "Lien de partage activé.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/drive/<file_id>/delete", methods=["POST"])
    @login_required
    def delete_drive_file(file_id: str):
        row = owned_file(file_id, "drive")
        file_path(row).unlink(missing_ok=True)
        if row["share_token"]:
            (
                Path(app.config["PREVIEW_DIR"])
                / f"{row['share_token']}.jpg"
            ).unlink(missing_ok=True)
        db().execute("DELETE FROM files WHERE id = ?", (file_id,))
        db().commit()
        flash("Fichier supprimé du drive.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/transfer/<file_id>/visibility", methods=["POST"])
    @login_required
    def toggle_transfer_visibility(file_id: str):
        row = owned_file(file_id, "transfer")
        if not is_whitelisted(current_user.username):
            abort(403)
        listed = 0 if row["listed"] else 1
        db().execute("UPDATE files SET listed = ? WHERE id = ?", (listed, file_id))
        db().commit()
        flash("Fichier retiré de l’accueil." if not listed else "Fichier visible sur l’accueil.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/admin")
    @admin_required
    def admin():
        total_storage = db().execute(
            "SELECT COALESCE(SUM(size), 0) AS total FROM files"
        ).fetchone()["total"]
        today = utc_now().date()
        start = today - timedelta(days=6)
        traffic_rows = db().execute(
            "SELECT substr(occurred_at, 1, 10) AS day, "
            "SUM(CASE WHEN direction = 'in' THEN bytes ELSE 0 END) AS incoming, "
            "SUM(CASE WHEN direction = 'out' THEN bytes ELSE 0 END) AS outgoing "
            "FROM traffic_events WHERE occurred_at >= ? GROUP BY day",
            (datetime.combine(start, datetime.min.time(), timezone.utc).isoformat(),),
        ).fetchall()
        traffic_by_day = {
            row["day"]: {"in": row["incoming"], "out": row["outgoing"]}
            for row in traffic_rows
        }
        days = []
        for offset in range(7):
            day = start + timedelta(days=offset)
            values = traffic_by_day.get(day.isoformat(), {"in": 0, "out": 0})
            days.append(
                {
                    "date": day,
                    "stored": values["in"],
                    "incoming": values["in"],
                    "outgoing": values["out"],
                }
            )
        return render_template(
            "admin.html",
            total_storage=total_storage,
            days=days,
            weekly_incoming=sum(day["incoming"] for day in days),
            weekly_outgoing=sum(day["outgoing"] for day in days),
        )

    @app.route("/health")
    def health():
        return {"status": "ok", "version": app.config["VERSION"]}

    def initialize_database_cli() -> None:
        init_db()
        print(f"Base de données initialisée : {app.config['DATABASE']}")

    app.extensions["hometransfert.init_db"] = init_db
    app.extensions["hometransfert.cleanup_expired"] = cleanup_expired
    app.extensions["hometransfert.db"] = db

    # Ensure the schema exists before the first request; setup.py also initializes it.
    init_db()
    if "--init-db" in sys.argv:
        initialize_database_cli()
        raise SystemExit(0)

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="127.0.0.1", port=8080, debug=False)

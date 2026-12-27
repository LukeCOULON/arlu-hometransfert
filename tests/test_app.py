import io
import os
import re
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import USER_DRIVE_LIMIT, create_app, utc_now


class HometransferTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.environment = patch.dict(
            os.environ,
            {
                "HOMETRANSFERT_SECRET_KEY": "test-secret",
                "HOMETRANSFERT_ADMIN_PASSWORDS": "admin=correct-horse-battery-staple",
                "HOMETRANSFERT_WHITELIST_PASSWORDS": "longterm=longterm-secret-pass",
                "HOMETRANSFERT_PUBLIC_URL": "https://files.example.test",
            },
        )
        self.environment.start()
        self.app = create_app(
            root=self.root,
            admin_users=["admin"],
            whitelist_users=["longterm"],
            testing=True,
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.environment.stop()
        self.temporary.cleanup()

    def csrf(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def signup(self, username, password, path="/signup"):
        token = self.csrf(path)
        return self.client.post(
            path,
            data={"csrf_token": token, "username": username, "password": password},
            follow_redirects=True,
        )

    def test_guest_upload_has_expiring_public_link_and_download(self):
        token = self.csrf("/")
        response = self.client.post(
            "/upload",
            data={
                "csrf_token": token,
                "file": (io.BytesIO(b"sample data"), "sample.txt"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        share_url = response.headers["Location"]
        share = self.client.get(share_url)
        self.assertEqual(share.status_code, 200)
        self.assertIn(b'property="og:image"', share.data)
        self.assertIn(b"data-copy-link", share.data)
        self.assertIn(b"data-share-link", share.data)
        self.assertIn(b"https://files.example.test/f/", share.data)
        preview = self.client.get(share_url + "/preview.jpg")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.content_type, "image/jpeg")
        with Image.open(io.BytesIO(preview.data)) as card:
            self.assertEqual(card.size, (1200, 630))
        preview.close()
        download = self.client.get(share_url + "/download")
        self.assertEqual(download.data, b"sample data")
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download.headers["Content-Disposition"])
        self.assertIn("filename=sample.txt", download.headers["Content-Disposition"])
        self.assertTrue(download.headers["Content-Type"].startswith("text/plain"))
        download.close()

        partial = self.client.get(
            share_url + "/download",
            headers={
                "Range": "bytes=0-3",
                "User-Agent": (
                    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                    "Mobile/15E148 Safari/604.1"
                ),
            },
        )
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(partial.data, b"samp")
        self.assertEqual(partial.headers["Content-Range"], "bytes 0-3/11")
        partial.close()

        head = self.client.head(share_url + "/download")
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head.data, b"")
        head.close()

        with self.app.app_context():
            row = self.app.extensions["hometransfert.db"]().execute(
                "SELECT expires_at, id FROM files WHERE kind = 'transfer'"
            ).fetchone()
            self.assertIsNotNone(row["expires_at"])
            expiry = datetime.fromisoformat(row["expires_at"])
            self.assertAlmostEqual(
                (expiry - utc_now()).total_seconds(),
                timedelta(hours=2).total_seconds(),
                delta=2,
            )
            outgoing = self.app.extensions["hometransfert.db"]().execute(
                "SELECT SUM(bytes) AS total FROM traffic_events WHERE direction = 'out'"
            ).fetchone()["total"]
            self.assertEqual(outgoing, 15)

    def test_admin_requires_reserved_secret_and_can_view_stats(self):
        invalid = self.signup("admin", "not-the-configured-secret")
        self.assertIn(b"secret administrateur est requis", invalid.data)

        valid = self.signup("admin", "correct-horse-battery-staple")
        self.assertIn(b"Administration", valid.data)
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Les 7 derniers jours", response.data)

    def test_drive_share_can_be_enabled_and_revoked(self):
        self.signup("member", "a-long-member-password")
        token = self.csrf("/dashboard")
        response = self.client.post(
            "/drive/upload",
            data={
                "csrf_token": token,
                "file": (io.BytesIO(b"drive contents"), "drive.txt"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"drive.txt", response.data)
        with self.app.app_context():
            row = self.app.extensions["hometransfert.db"]().execute(
                "SELECT id FROM files WHERE kind = 'drive'"
            ).fetchone()
            file_id = row["id"]

        token = self.csrf("/dashboard")
        enabled = self.client.post(
            f"/drive/{file_id}/share",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn(b"D\xc3\xa9sactiver le lien", enabled.data)
        with self.app.app_context():
            row = self.app.extensions["hometransfert.db"]().execute(
                "SELECT share_token FROM files WHERE id = ?",
                (file_id,),
            ).fetchone()
            share_token = row["share_token"]
        self.assertEqual(self.client.get(f"/f/{share_token}").status_code, 200)
        preview = self.client.get(f"/f/{share_token}/preview.jpg")
        self.assertEqual(preview.status_code, 200)
        preview.close()
        cached_preview = self.root / "instance" / "previews" / f"{share_token}.jpg"
        self.assertTrue(cached_preview.is_file())

        token = self.csrf("/dashboard")
        self.client.post(
            f"/drive/{file_id}/share",
            data={"csrf_token": token},
        )
        self.assertEqual(self.client.get(f"/f/{share_token}").status_code, 404)
        self.assertFalse(cached_preview.exists())

    def test_standard_drive_quota_rejects_file_over_remaining_space(self):
        self.signup("member", "a-long-member-password")
        with self.app.app_context():
            db = self.app.extensions["hometransfert.db"]()
            owner_id = db.execute(
                "SELECT id FROM users WHERE username = 'member'"
            ).fetchone()["id"]
            db.execute(
                "INSERT INTO files "
                "(id, owner_id, original_name, stored_name, size, kind, created_at) "
                "VALUES ('full-drive', ?, 'existing.bin', 'existing.bin', ?, 'drive', ?)",
                (owner_id, USER_DRIVE_LIMIT, utc_now().isoformat()),
            )
            db.commit()

        token = self.csrf("/dashboard")
        response = self.client.post(
            "/drive/upload",
            data={
                "csrf_token": token,
                "file": (io.BytesIO(b"one more byte"), "extra.txt"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"drive de 10 Go est plein", response.data)
        response.close()
        with self.app.app_context():
            count = self.app.extensions["hometransfert.db"]().execute(
                "SELECT COUNT(*) AS count FROM files WHERE owner_id = ? AND kind = 'drive'",
                (owner_id,),
            ).fetchone()["count"]
            self.assertEqual(count, 1)

    def test_qr_code_is_generated_locally_as_png(self):
        token = self.csrf("/")
        response = self.client.post(
            "/upload",
            data={
                "csrf_token": token,
                "file": (io.BytesIO(b"qr"), "qr.txt"),
            },
            content_type="multipart/form-data",
        )
        share_url = response.headers["Location"]
        qr_response = self.client.get(share_url + "/qr.png")
        self.assertEqual(qr_response.status_code, 200)
        self.assertEqual(qr_response.content_type, "image/png")
        self.assertTrue(qr_response.data.startswith(b"\x89PNG\r\n\x1a\n"))
        qr_response.close()

    def test_photo_preview_is_resized_and_compressed(self):
        photo = Image.effect_noise((900, 450), 100).convert("RGB")
        original = io.BytesIO()
        photo.save(original, format="JPEG", quality=95)
        original_bytes = original.getvalue()
        token = self.csrf("/")
        response = self.client.post(
            "/upload",
            data={
                "csrf_token": token,
                "file": (io.BytesIO(original_bytes), "photo.jpg"),
            },
            content_type="multipart/form-data",
        )

        preview = self.client.get(response.headers["Location"] + "/preview.jpg")

        self.assertEqual(preview.status_code, 200)
        self.assertLess(len(preview.data), len(original_bytes))
        with Image.open(io.BytesIO(preview.data)) as thumbnail:
            self.assertEqual(thumbnail.size, (1200, 630))
        preview.close()

    def test_expired_transfer_is_removed_on_next_request(self):
        token = self.csrf("/")
        response = self.client.post(
            "/upload",
            data={
                "csrf_token": token,
                "file": (io.BytesIO(b"expired"), "expired.txt"),
            },
            content_type="multipart/form-data",
        )
        share_url = response.headers["Location"]
        share_token = share_url.rsplit("/", 1)[-1]
        with self.app.app_context():
            db = self.app.extensions["hometransfert.db"]()
            row = db.execute(
                "SELECT stored_name FROM files WHERE share_token = ?",
                (share_token,),
            ).fetchone()
            stored_path = self.root / "data" / "uploads" / row["stored_name"]
        preview = self.client.get(share_url + "/preview.jpg")
        self.assertEqual(preview.status_code, 200)
        preview.close()
        preview_path = self.root / "instance" / "previews" / f"{share_token}.jpg"
        self.assertTrue(preview_path.is_file())
        with self.app.app_context():
            db = self.app.extensions["hometransfert.db"]()
            db.execute(
                "UPDATE files SET expires_at = ? WHERE share_token = ?",
                ((utc_now() - timedelta(minutes=1)).isoformat(), share_token),
            )
            db.commit()

        self.assertEqual(self.client.get(share_url).status_code, 404)
        self.assertFalse(stored_path.exists())
        self.assertFalse(preview_path.exists())

    def test_whitelisted_owner_can_publish_transfer_on_homepage(self):
        self.signup("longterm", "longterm-secret-pass")
        token = self.csrf("/")
        response = self.client.post(
            "/upload",
            data={
                "csrf_token": token,
                "file": (io.BytesIO(b"public"), "public.txt"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        file_id = response.headers["Location"].split("/")[-1]
        with self.app.app_context():
            row = self.app.extensions["hometransfert.db"]().execute(
                "SELECT id, expires_at FROM files WHERE kind = 'transfer'"
            ).fetchone()
            file_id = row["id"]
            self.assertIsNone(row["expires_at"])
        token = self.csrf("/dashboard")
        toggled = self.client.post(
            f"/transfer/{file_id}/visibility",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(toggled.status_code, 200)
        home = self.client.get("/")
        self.assertIn(b"public.txt", home.data)


if __name__ == "__main__":
    unittest.main()

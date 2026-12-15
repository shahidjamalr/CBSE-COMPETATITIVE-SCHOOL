"""Access-control tests. Run with .venv/bin/python -m unittest -v test_access."""
import os
import re
import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from flask import Flask, jsonify

if __package__:
    from . import access
else:
    import access


def _login_form(client, username, password):
    page = client.get("/login")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
    return {"username": username, "password": password, "csrf_token": token}


def _staff_command(app, args, password):
    return app.test_cli_runner().invoke(args=args, input=password + "\n" + password + "\n")


def sign_in(client, role="admin", username=None):
    """Create and sign in a test user. Use *only* with a temporary testing database."""
    if not client.application.testing:
        raise RuntimeError("Use sign_in with a temporary test application only")
    username = username or ("test-" + secrets.token_hex(6))
    password = secrets.token_urlsafe(24)
    added = _staff_command(client.application, ["staff-add", username, "--role", role], password)
    if added.exit_code:
        raise AssertionError(added.output) from added.exception
    result = client.post("/login", data=_login_form(client, username, password))
    if result.status_code != 303:
        raise AssertionError("Expected a redirect after login")
    with client.session_transaction() as saved:
        return saved["csrf"]


class AccessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in ("DEVICE_KEY", "ENROLL_KEY", "SYNC_KEY", "HTTPS"):
            os.environ.pop("GATEVISION_" + key, None)
        self.app = self.make_app()
        self.client = self.app.test_client()

    def connect(self):
        con = sqlite3.connect(self.directory / "staff.sqlite3")
        con.row_factory = sqlite3.Row
        return con

    def make_app(self, mode="gate"):
        app = Flask(__name__)
        app.testing = True
        with closing(self.connect()) as con, con:
            access.initialize(con)
        access.install(app, self.connect, mode, self.directory)

        def who():
            return jsonify(user=access.current_user(), admin=access.is_admin(),
                           device=access.device_authorized())

        for name in ("health", "experience", "learning_lab", "attendance_report_page",
                     "dashboard_api", "attendance_csv", "other"):
            app.add_url_rule("/api/" + name, name, who)
        for name in ("match", "record_attendance", "enroll", "ingest", "correction"):
            app.add_url_rule("/api/" + name, name, who, methods=["POST"])
        app.add_url_rule("/dashboard", "dashboard", who)
        return app

    def test_public_boundaries(self):
        self.assertEqual(self.client.get("/dashboard").location, "/login")
        for name in ("health", "experience", "learning_lab"):
            self.assertEqual(self.client.get("/api/" + name).status_code, 200)
        for name in ("attendance_report_page", "dashboard_api", "attendance_csv"):
            route = "/api/" + name
            self.assertEqual(self.client.get(route + "?demo=1").status_code, 200)
            self.assertEqual(self.client.head(route + "?demo=1").status_code, 200)
            for suffix in ("", "?demo=0", "?demo=1&demo=0"):
                self.assertEqual(self.client.get(route + suffix).status_code, 401)
        self.assertEqual(self.client.get("/api/other?demo=1").status_code, 401)
        self.assertEqual(self.client.post("/api/correction?demo=1").status_code, 401)
        self.assertEqual(self.client.post("/login", data={"username": "x"}).status_code, 403)

    def test_roles_csrf_logout_and_cookie_replay(self):
        for role in ("admin", "viewer"):
            token = sign_in(self.client, role=role, username=role)
            view = self.client.get("/dashboard")
            self.assertTrue(view.cache_control.no_store)
            self.assertEqual(view.json["user"], role)
            self.assertEqual(view.json["admin"], role == "admin")
            self.assertEqual(self.client.post("/api/correction").status_code, 403)
            self.assertEqual(self.client.post("/api/correction", data={"csrf_token": "ø"}).status_code, 403)
            valid = self.client.post("/api/correction", json={}, headers={"X-CSRF-Token": token})
            self.assertEqual(valid.status_code, 200 if role == "admin" else 403)
            self.assertEqual(self.client.post("/api/match").status_code, 401)
            self.assertEqual(self.client.post("/logout").status_code, 403)
            cookie = self.app.config["SESSION_COOKIE_NAME"]
            old = self.client.get_cookie(cookie).value
            self.assertEqual(self.client.post("/logout", data={"csrf_token": token}).status_code, 303)
            self.client.set_cookie(cookie, old)
            self.assertEqual(self.client.get("/api/other").status_code, 401)

    def test_password_reset_and_expiration(self):
        sign_in(self.client, username="office")
        new_password = secrets.token_urlsafe(24)
        result = _staff_command(self.app, ["staff-reset", "office"], new_password)
        self.assertEqual(result.exit_code, 0)
        self.assertNotIn(new_password, result.output)
        with closing(self.connect()) as con:
            stored = con.execute("SELECT password_hash FROM staff_accounts").fetchone()[0]
            self.assertNotIn(new_password, stored)
            self.assertTrue(stored.startswith(access.HASH_METHOD + "$"))
        self.assertEqual(self.client.get("/api/other").status_code, 401)
        form = _login_form(self.client, "OFFICE", new_password)
        self.assertEqual(self.client.post("/login", data=form).status_code, 303)
        with closing(self.connect()) as con, con:
            con.execute("UPDATE staff_sessions SET expires=0")
        self.assertEqual(self.client.get("/api/other").status_code, 401)
        self.assertNotEqual(_staff_command(self.app, ["staff-add", "office"], new_password).exit_code, 0)
        self.assertNotEqual(_staff_command(self.app, ["staff-add", "another"], "weak").exit_code, 0)

    def test_throttle_shared_by_login_sessions(self):
        for _ in range(access.USER_LIMIT):
            other = self.app.test_client()
            result = other.post("/login", data=_login_form(other, "guest", "invalid"))
            self.assertEqual(result.status_code, 401)
        result = self.client.post("/login", data=_login_form(self.client, "GUEST", "invalid"))
        self.assertEqual(result.status_code, 429)
        self.assertIn("Retry-After", result.headers)
        with closing(self.connect()) as con, con:
            con.execute("UPDATE staff_attempts SET attempted=0")
        self.assertEqual(self.client.post("/login", data=_login_form(self.client, "guest", "invalid")).status_code, 401)

    def test_separate_local_credentials(self):
        for purpose in ("device", "enroll"):
            path = self.directory / (purpose + ".key")
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            headers = {"Authorization": "Bearer " + path.read_text()}
            self.assertTrue(self.client.get("/api/health", headers=headers).json["device"])
            self.assertEqual(self.client.get("/api/other", headers=headers).status_code, 401)
            for endpoint in ("enroll", "match", "record_attendance", "ingest"):
                expected = {"enroll"} if purpose == "enroll" else {"match", "record_attendance"}
                self.assertEqual(self.client.post("/api/" + endpoint + "?demo=1", headers=headers).status_code,
                                 200 if endpoint in expected else 401)
        self.assertFalse(self.client.get("/api/health").json["device"])
        self.assertEqual(self.client.post("/api/match?demo=1").status_code, 401)
        second = self.make_app()
        self.assertEqual(second.secret_key, self.app.secret_key)

    def test_office_separation_and_https(self):
        with self.assertRaisesRegex(RuntimeError, "GATEVISION_SYNC_KEY"):
            self.make_app("office")
        key = secrets.token_urlsafe(32)
        with patch.dict(os.environ, GATEVISION_SYNC_KEY=key, GATEVISION_HTTPS="1"):
            client = self.make_app("office").test_client()
        cookie = client.get("/login").headers["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Lax", "__Host-"):
            self.assertIn(flag, cookie)
        headers = {"Authorization": "Bearer " + key}
        self.assertEqual(client.post("/api/ingest", headers=headers).status_code, 200)
        self.assertEqual(client.post("/api/ingest").status_code, 401)
        self.assertEqual(client.post("/api/match", headers=headers).status_code, 401)
        self.assertEqual(client.get("/api/other", headers=headers).status_code, 401)
        self.assertFalse(client.get("/api/health", headers=headers).json["device"])


if __name__ == "__main__":
    unittest.main()

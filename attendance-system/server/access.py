"""Separate human sessions, gate credentials and public, synthetic previews."""

import hashlib
import os
import re
import secrets
import tempfile
import time
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import click
from flask import current_app, g, jsonify, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

# Python on some Macs has no hashlib.scrypt.
HASH_METHOD = "pbkdf2:sha256:600000"
SESSION_TTL = 8 * 60 * 60
LOGIN_WINDOW = 5 * 60
USER_LIMIT, SOURCE_LIMIT = 5, 25
READ = {"GET", "HEAD"}
PUBLIC = {"static", "experience", "health", "learning_lab"}
REPORTS = {"attendance_report_page", "dashboard_api", "attendance_csv"}
DEVICE_ROUTES = {"match": "device", "record_attendance": "device",
                 "enroll": "enroll", "ingest": "sync"}


def initialize(con):
    """Idempotent additions to the caller's database, with no default staff user."""
    con.execute("""CREATE TABLE IF NOT EXISTS staff_accounts (
        username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin', 'viewer')))""")
    con.execute("""CREATE TABLE IF NOT EXISTS staff_sessions (
        digest TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES staff_accounts(username),
        expires INTEGER NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS staff_attempts (
        id INTEGER PRIMARY KEY, username TEXT NOT NULL, source TEXT NOT NULL,
        attempted INTEGER NOT NULL)""")


def _private_key(directory, name):
    """Create a key once, even when multiple workers start together."""
    path = directory / name
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
            temp.write(secrets.token_urlsafe(32).encode("ascii"))
        try:
            os.link(temp.name, path)  # Atomic and never replaces another process's key.
        except FileExistsError:
            pass
        finally:
            os.unlink(temp.name)
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise RuntimeError(f"{path} must be a private file readable only by its owner")
    return path.read_text(encoding="ascii").strip()


def _configure_keys(app, mode, directory):
    if mode not in {"gate", "office"}:
        raise RuntimeError("Unknown GateVision mode")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    app.secret_key = _private_key(directory, "session.key")
    keys = {}
    for purpose in (("device", "enroll") if mode == "gate" else ("sync",)):
        variable = f"GATEVISION_{purpose.upper()}_KEY"
        if variable in os.environ:
            keys[purpose] = os.environ[variable]
        elif purpose == "sync":
            raise RuntimeError("Office mode requires GATEVISION_SYNC_KEY")
        else:
            keys[purpose] = _private_key(directory, purpose + ".key")
    values = [app.secret_key, *keys.values()]
    if any(not re.fullmatch(r"[!-~]{32,256}", v) for v in values) or len(set(values)) != len(values):
        raise RuntimeError("Use distinct random keys with 32–256 printable ASCII characters and no spaces")
    app.extensions["gatevision_keys"] = keys


def _authorized(purpose):
    secret = current_app.extensions["gatevision_keys"].get(purpose)
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return bool(secret and scheme.lower() == "bearer" and token.isascii()
                and secrets.compare_digest(token, secret))


def device_authorized():
    """Both local clients may read the enrollment count on /health."""
    return _authorized("device") or _authorized("enroll")


def current_user():
    return g.get("staff_name")


def is_admin():
    return g.get("staff_role") == "admin"


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def _csrf_valid():
    provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    return bool(provided and provided.isascii()
                and secrets.compare_digest(provided, session.get("csrf", "")))


def _digest():
    return hashlib.sha256(session["sid"].encode("ascii")).hexdigest()


def _reserve_login(con, username):
    # Reserve a slot before hashing so concurrent requests cannot evade the limit.
    # Trust only a single local TLS proxy that overwrites X-Forwarded-For.
    source = request.remote_addr or "unknown"
    if current_app.config["SESSION_COOKIE_SECURE"] and source in {"127.0.0.1", "::1"}:
        source = request.headers.get("X-Forwarded-For", source).split(",")[-1].strip()[:64]
    now = int(time.time())
    with con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM staff_attempts WHERE attempted<=?", (now - LOGIN_WINDOW,))
        count, source_count = con.execute("""SELECT count(*) FILTER (WHERE username=?),
            count(*) FILTER (WHERE source=?) FROM staff_attempts""", (username, source)).fetchone()
        if count >= USER_LIMIT or source_count >= SOURCE_LIMIT:
            return None
        return con.execute("INSERT INTO staff_attempts(username,source,attempted) VALUES(?,?,?)",
                           (username, source, now)).lastrowid


def _login(con, username, password):
    attempt = _reserve_login(con, username)
    if attempt is None:
        return 429
    row = con.execute("SELECT password_hash FROM staff_accounts WHERE username=?", (username,)).fetchone()
    # Unknown names perform the same expensive password check as known names.
    stored = row[0] if row else HASH_METHOD + "$unknown$" + "0" * 64
    if len(password) > 256 or not check_password_hash(stored, password) or not row:
        return 401
    now = int(time.time())
    with con:
        con.execute("BEGIN IMMEDIATE")
        # Do not create a session if an administrator just reset the password.
        if not con.execute("SELECT 1 FROM staff_accounts WHERE username=? AND password_hash=?",
                           (username, stored)).fetchone():
            return 401
        con.execute("DELETE FROM staff_attempts WHERE username=? AND id<=?", (username, attempt))
        con.execute("DELETE FROM staff_sessions WHERE expires<=?", (now,))
        if session.get("sid"):
            con.execute("DELETE FROM staff_sessions WHERE digest=?", (_digest(),))
        session.clear()
        session["sid"] = secrets.token_urlsafe(32)
        csrf_token()
        con.execute("INSERT INTO staff_sessions(digest,username,expires) VALUES(?,?,?)",
                    (_digest(), username, now + SESSION_TTL))
    return 200


def _load_user(connect):
    if session.get("sid"):
        with closing(connect()) as con:
            row = con.execute("""SELECT a.username,a.role FROM staff_accounts a
                JOIN staff_sessions s ON s.username=a.username
                WHERE s.digest=? AND s.expires>?""", (_digest(), int(time.time()))).fetchone()
        if row:
            g.staff_name, g.staff_role = row["username"], row["role"]
        else:
            session.clear()


def _failure(message, code):
    if request.path.startswith("/api/") or request.is_json:
        return jsonify(error=message), code
    return message, code, {"Content-Type": "text/plain; charset=utf-8"}


def install(app, connect, mode, state_dir):
    """Install once per application. Unlisted views default to staff access."""
    _configure_keys(app, mode, Path(state_dir))
    secure = os.environ.get("GATEVISION_HTTPS") == "1"
    app.config.update(
        SESSION_COOKIE_NAME=("__Host-" if secure else "") + "gatevision-" + mode,
        SESSION_COOKIE_SECURE=secure, SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax", SESSION_REFRESH_EACH_REQUEST=False,
        PERMANENT_SESSION_LIFETIME=timedelta(seconds=SESSION_TTL),
    )

    @app.context_processor
    def staff_context():
        return dict(csrf_token=csrf_token, staff_name=current_user(), is_admin=is_admin())

    @app.before_request
    def authorize():
        endpoint = request.endpoint
        if endpoint is None:  # Let Flask render its ordinary 404 or 405.
            return
        if request.method in READ:
            if endpoint in PUBLIC or endpoint == "login":
                return
            if endpoint in REPORTS and request.args.getlist("demo") == ["1"]:
                return
        if endpoint in DEVICE_ROUTES:
            if request.method != "POST" or not _authorized(DEVICE_ROUTES[endpoint]):
                return _failure("A valid device credential is required.", 401)
            return
        if endpoint != "login":
            _load_user(connect)
            if not current_user():
                if request.method in READ and not request.path.startswith("/api/"):
                    return redirect("/login")
                return _failure("Staff sign-in required.", 401)
        if request.method not in READ:
            if endpoint not in {"login", "logout"} and not is_admin():
                return _failure("Administrator access required.", 403)
            if not _csrf_valid():
                return _failure("Form expired. Reload the page and try again.", 403)

    @app.after_request
    def protect(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.endpoint != "static":
            response.cache_control.no_store = True
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            return render_template("login.html")
        name = request.form.get("username", "").strip().lower()
        if not re.fullmatch(r"[a-z0-9_.-]{1,64}", name):
            name = ""
        with closing(connect()) as con:
            status = _login(con, name, request.form.get("password", ""))
        if status == 200:
            return redirect("/dashboard", code=303)
        if status == 429:
            return (render_template("login.html", error="Too many attempts. Try again in five minutes."),
                    429, {"Retry-After": str(LOGIN_WINDOW)})
        return render_template("login.html", error="Check your username and password."), 401

    @app.post("/logout")
    def logout():
        with closing(connect()) as con, con:
            con.execute("DELETE FROM staff_sessions WHERE digest=?", (_digest(),))
        session.clear()
        return redirect("/login", code=303)

    def set_password(username, role=None):
        username = username.lower()
        if not re.fullmatch(r"[a-z0-9_.-]{1,64}", username):
            raise click.ClickException("Use 1–64 letters, numbers, dots, underscores or hyphens.")
        password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
        if not 15 <= len(password) <= 256 or not password.strip():
            raise click.ClickException("Use a unique passphrase of 15–256 characters.")
        hashed = generate_password_hash(password, method=HASH_METHOD)
        with closing(connect()) as con, con:
            if role is not None:
                created = con.execute("""INSERT INTO staff_accounts(username,password_hash,role)
                    VALUES(?,?,?) ON CONFLICT(username) DO NOTHING""", (username, hashed, role))
                if not created.rowcount:
                    raise click.ClickException("That username already exists.")
            else:
                changed = con.execute("UPDATE staff_accounts SET password_hash=? WHERE username=?",
                                      (hashed, username))
                if not changed.rowcount:
                    raise click.ClickException("Unknown staff username.")
                con.execute("DELETE FROM staff_sessions WHERE username=?", (username,))
            con.execute("DELETE FROM staff_attempts WHERE username=?", (username,))
        click.echo(f"Created {role} account {username}." if role else f"Password reset for {username}. Signed out all sessions.")

    @app.cli.command("staff-add")
    @click.argument("username")
    @click.option("--role", type=click.Choice(["viewer", "admin"]), default="viewer", show_default=True)
    def staff_add(username, role):
        """Create an individual staff sign-in."""
        set_password(username, role)

    @app.cli.command("staff-reset")
    @click.argument("username")
    def staff_reset(username):
        """Replace a password and revoke that user's sessions."""
        set_password(username)

# Staff access in GateVision

Start with the fictional [demo dashboard](http://127.0.0.1:5055/dashboard?demo=1) or [3D tour](http://127.0.0.1:5055/experience?demo=1) while Flask is running on your Mac. Anyone can view the sample data. The staff register, its CSV downloads and its API require sign-in.

## First exercise · Protect the register

Open Terminal in the `server` folder, using the same database and environment as the running Flask app. The command below creates an individual staff account in that database. Replace `office1` with your chosen username.

```sh
.venv/bin/python -m flask --app app staff-add office1 --role admin
```

Type a unique passphrase of 15–256 characters twice. Terminal hides it as you type. Never paste a password, key or session cookie into a chat. The application ships with no default staff password.

1. Open [staff sign-in](http://127.0.0.1:5055/login) and enter the new credentials.
2. View the [register](http://127.0.0.1:5055/dashboard) and sign out. In a private browser window, open the register again. You should see the sign-in form.
3. Visit the [demo dashboard](http://127.0.0.1:5055/dashboard?demo=1). It should work without signing in. Checking a URL is only one part of access control. The server also checks which endpoint and HTTP method you requested.

For a person who only reads reports, create a second account. A viewer can read and export records. An administrator can also post corrections. Limit both roles to authorized staff.

```sh
.venv/bin/python -m flask --app app staff-add reader1 --role viewer
```

A trusted operator with access to the server terminal can reset a password. The reset revokes that user's existing sessions.

```sh
.venv/bin/python -m flask --app app staff-reset office1
```

## What the code does

- **Authentication** checks who is signing in. Werkzeug uses PBKDF2 with a random salt and 600,000 SHA-256 iterations. SQLite stores the resulting password hash. The original password cannot be retrieved through the app.
- **A session** lets the browser stay signed in. The browser sends a signed, HTTP-only cookie containing a random session identifier. The database stores a digest of that identifier and an expiry time. Sessions last at most eight hours. Signing out revokes the current session immediately. Sign out when leaving a shared desk.
- **Authorization** checks what the user can do. Flask runs `authorize()` in [access.py](access.py) before each protected view. A viewer receives HTTP 403 if they try an administrator action. An unsigned API caller receives HTTP 401.
- **CSRF protection** checks for a random value that belongs to the same session when a form changes data, including sign-in and sign-out. A stale form may need a refresh.
- **Throttling** limits attempts to five per username or 25 per source address in a five-minute window. Failed attempts count across browser sessions. Wait five minutes after an HTTP 429 response.

Run the access tests whenever you change an endpoint. They create temporary databases, test both roles, try to reuse a signed-out cookie, check the public demo boundary and verify that one device's key cannot authorize another device's actions.

```sh
.venv/bin/python -m unittest -v test_access
```

## Device credentials

By default GateVision stores keys in the private `.gatevision/` directory under `server`. Keep this directory outside public web folders, repositories, logs, email and shared drives. Protect the operating system account that owns the service. A person able to run the staff CLI with write access to the database can manage staff accounts.

| Credential | Purpose |
| --- | --- |
| `session.key` | Flask uses this local secret to sign browser cookies. |
| `device.key` | The gate uses this key to match a face and request a check-in. |
| `enroll.key` | The operator uses this key to register a face. Keep this key away from an unattended kiosk. |
| `GATEVISION_SYNC_KEY` | The optional office receiver uses a separate secret shared with the sync worker. |

The gate creates its local device keys automatically. `GATEVISION_DEVICE_KEY` and `GATEVISION_ENROLL_KEY` override the corresponding files. Every key must be distinct, randomly generated, and contain 32–256 printable ASCII characters without spaces. A credential authenticates a client. It cannot establish that a student is physically present. Use only approved test data and validate the entire process before school use.

The gate and office store their staff accounts separately. Keep the development server on loopback. Only use `GATEVISION_HTTPS=1` when HTTPS is set up. This enables secure cookies and assumes a single local TLS proxy replaces the client IP header. After recovering a database snapshot, review staff accounts, reset credentials as needed and rotate the session key before reopening access. A backup may contain older password hashes and sessions.

## Further reading

- [Flask security guidance](https://flask.palletsprojects.com/en/stable/web-security/)
- [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)

# Case Trainer website

The same quizzes as the desktop app, in a browser, with accounts. The desktop app is unchanged
for you: both use the same content (`content/`), the same quiz types (`plugins/`) and the same
engine (`engine.py`, which has no window code in it).

## Run it on your computer

```
pip install -r requirements-web.txt
python -m web.admin create-user yourname      # asks for a password
python wsgi.py                                # http://127.0.0.1:5000
```

People can also register themselves on the site. To keep it to people you invite, set an invite
code (below) or close registration and create users with `python -m web.admin create-user NAME`.

Other admin commands: `reset-password NAME`, `delete-user NAME`, `list-users`.

## Settings (environment variables)

| Variable | Meaning |
|---|---|
| `CT_SECRET_KEY` | Signs the login cookies. Set a long random value in production. If unset, one is generated into `instance/secret_key`. |
| `CT_DB` | Database file. Default `instance/case_trainer.db`. |
| `CT_INVITE_CODE` | If set, registering needs this code. |
| `CT_REGISTRATION` | `closed` switches the register page off. |
| `CT_PROXY` | `1` when running behind Fly.io / nginx so the real visitor address is used. |
| `CT_DEV` | `1` allows login cookies over plain http (only for local testing). |

Quiz options (questions per round, hints, notes, umlaut leniency, retype, second chance) come
from the same `cfg.ini` as the desktop app.

## Pages

Quizzes (grouped by level, with the due-for-review banner), statistics, **Reference** (the
colour-coded tables; click a row for example sentences) and the **Grammar guide**. After you
answer a question, *See in reference* opens the matching table row or guide topic in a panel
next to the question (without JavaScript it opens as a normal page in the same tab). The pages
read the same `cases.ini` and `guide.txt` as the desktop window, and the colours come from
`palettes.py`, so both apps always match.

## What is in place for security

- Passwords: salted scrypt hashes; at least 10 characters; never stored or logged in clear text.
- Login: five wrong passwords for one name (or 30 from one address) lock it for 15 minutes.
  Unknown names take as long as known ones, so the form does not reveal who has an account.
- Sessions: signed, HttpOnly, SameSite=Lax and Secure cookies; a new session on every login;
  changing the password logs every other device out.
- Every form carries a CSRF token. Strict Content-Security-Policy (no inline scripts or styles),
  no framing, no content sniffing, pages are not cached.
- The correct answers never reach the browser before a question is answered; answers are
  checked on the server. Resubmitting an old form (back button, double click) is ignored.
- Everyone sees only their own history; quiz ids are looked up in a list, never used as paths.
- Users can export all their data and delete their account.

## Not built yet (suggested order)

1. Password reset by email (needs a mail service). Until then, `reset-password` on the server.
2. Two-factor login with an authenticator app (TOTP). The `users.totp_secret` column is ready.
3. argon2id instead of scrypt (`pip install argon2-cffi`); passkeys later.
4. Per-user settings (everyone currently uses the server's `cfg.ini`).
5. Importing a desktop `history.json` into an account.
6. Backups of the database file (on Fly.io: volume snapshots plus a copy off the machine).

## Tests

```
pip install pytest
python -m pytest tests
```

## Putting it online (Fly.io outline, not tested here)

```
fly launch --no-deploy                 # accept the Dockerfile
fly volumes create case_trainer_data --size 1
fly secrets set CT_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
fly secrets set CT_INVITE_CODE=choose-a-code
fly deploy
```

In the generated `fly.toml` add a mount (`source = "case_trainer_data"`, `destination = "/data"`)
and keep a single machine: the SQLite file lives on that volume. `CT_DB` and `CT_PROXY` are
already set in the Dockerfile. Fly provides HTTPS; set `force_https = true`.

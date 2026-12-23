# Case Trainer website

The same quizzes as the desktop app, in a browser, with accounts. The desktop app is unchanged
for you: both use the same content (`content/`), the same quiz types (`plugins/`) and the same
engine (`casetrainer/engine.py`, which has no window code in it).

## Run it on your computer

```
pip install -r web/requirements.txt
python -m web.admin create-user yourname      # asks for a password
python -m web.wsgi                            # http://127.0.0.1:5000
```

People can also register themselves on the site. To keep it to people you invite, set an invite
code (below) or close registration and create users with `python -m web.admin create-user NAME`.

Other admin commands: `reset-password NAME`, `delete-user NAME`, `list-users`,
`set-email NAME ADDRESS` (the address counts as confirmed), `disable-2fa NAME` (for a user who
lost the phone and the recovery codes; it switches the authenticator app and passkeys off). `create-user NAME ADDRESS` also takes an address.
For roles and the site lock see "Admin pages".

## Settings (environment variables)

| Variable | Meaning |
|---|---|
| `CT_SECRET_KEY` | Signs the login cookies. Set a long random value in production. If unset, one is generated into `instance/secret_key`. |
| `CT_DB` | Database file. Default `instance/case_trainer.db`. |
| `CT_INVITE_CODE` | If set, registering needs this code. |
| `CT_REGISTRATION` | `closed` switches the register page off. Only the starting value: once someone uses the switch on the admin page, that choice counts. |
| `CT_PROXY` | `1` when running behind Fly.io / nginx so the real visitor address is used. |
| `CT_DEV` | `1` allows login cookies over plain http (only for local testing). |
| `CT_BASE_URL` | The site's public address, for example `https://trainer.example.org`. Links in e-mails are built from it (never from the request), and it must be `https://` when SMTP is on. |
| `CT_MAIL` | `smtp`, `console` (prints mails to the log, for development) or `off`. Default: `smtp` if `CT_SMTP_HOST` is set, else `off`. |
| `CT_SMTP_HOST`, `CT_SMTP_PORT`, `CT_SMTP_USER`, `CT_SMTP_PASSWORD` | The mail server. Port 465 (default) uses TLS from the start, any other port uses STARTTLS. |
| `CT_MAIL_FROM` | The sender, a plain address such as `noreply@example.org`. |
| `CT_D1_ACCOUNT_ID`, `CT_D1_DATABASE_ID`, `CT_D1_API_TOKEN` | Use a Cloudflare D1 database instead of the SQLite file (all three are needed; see "Cloudflare D1"). `CT_SECRET_KEY` must then be set too. |
| `CT_TURNSTILE_SITE_KEY`, `CT_TURNSTILE_SECRET` | Optional: Cloudflare Turnstile on the login, registration and forgot-password forms (see "Turnstile"). The site key is public (`vars`); the secret is a Worker secret. Both are needed. |
| `CT_D1_API` | Optional: another address for the D1 API (default `https://api.cloudflare.com/client/v4`). |
| `CT_SITE_NAME` | Name used in e-mails. Default `Case Trainer`. |

Quiz options (questions per round, hints, notes, umlaut leniency, retype, second chance) come
from the same `cfg.ini` as the desktop app.

## Pages

Quizzes (grouped by level, with the due-for-review banner), statistics, **Reference** (the
colour-coded tables; click a row for example sentences) and the **Grammar guide**. After you
answer a question, *See in reference* opens the matching table row or guide topic in a panel
next to the question (without JavaScript it opens as a normal page in the same tab). The pages
read the same `cases.ini` and `guide.txt` as the desktop window, and the colours come from
`casetrainer/palettes.py`, so both apps always match.

## What is in place for security

- Passwords: salted scrypt hashes, never stored or logged in clear text. New ones have at least 12
  characters (15 for admins) and are refused when they are easy to guess or known from a data leak
  (`web/passwords.py`). For the leak check only the first five characters of the SHA-1 hash go to
  `api.pwnedpasswords.com` ("Have I Been Pwned", no key needed). If that service does not answer
  within 3 seconds, the password is accepted and the log says so. Old passwords keep working until
  they are changed.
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

## E-mail, password reset and two-factor login

With `CT_MAIL` / `CT_SMTP_*` set, the site

- asks for an optional e-mail address at registration and sends a confirmation link
  (valid 24 hours); the address can be changed on the account page (password needed, the old
  address is told, the new one is confirmed again);
- sends new users a short **welcome message** about the pages of the app once the address is
  confirmed. Users without an address, and those who have not confirmed theirs after 24 hours, see
  the same text as a page before the quiz menu opens (also when the site sends no e-mail). Each new
  user gets it once, accounts from before this feature not at all; anyone can read it under
  Settings, Account, *How the app works*. The text for all three is `web/welcome.ini`, the rules
  are in `web/welcome.py`;
- offers **Forgot your password?** on the login page: a link valid 30 minutes that works once.
  It only goes to confirmed addresses, the page answers the same for known and unknown
  addresses, at most three requests per address per 15 minutes, and finishing a reset logs
  every other device out and sends a notice;
- sends a **new-login alert** when someone logs in from a browser it has not seen (on by default,
  switch off on the account page). Only a keyed hash of browser and network is stored;
- supports **two-factor login** with any authenticator app (TOTP, RFC 6238, standard library
  only), eight one-time recovery codes shown once, replay protection, and a lockout after five
  wrong codes. The page shows a QR code to scan, an `otpauth://` link for an app on the same
  device (on phones instead of the code) and the key to type. `web/qr.py` draws the code on the
  server without a library, so the key goes to no other service.

Without mail settings none of the e-mail features appear and the site works as before
(`reset-password` on the server). Tokens are random, stored only as SHA-256 hashes, single use
and tied to the address they were sent to. The authenticator secret is stored in the database in
clear text (it has to be, to check codes), so protect the database file like the password
hashes. Registering with an address that is taken says so, which tells a stranger that the
address has an account here; that is the usual trade-off for a small site.

## The data layer

All database access goes through `web/repo.py`: `repo.users`, `repo.guard` (throttling, e-mail
tokens, remembered browsers) and `repo.learning` (history and the round in progress). No view
contains SQL, and every method saves its own change. `web/db.py` holds the SQLite schema, adds
the new columns to older databases when the site starts, and `get_repo()` hands the objects to
the views. Another database means writing three classes with the same methods and returning
them from `get_repo()`.

## Cloudflare

DNS, HTTPS and the e-mail go through Cloudflare in every variant. Not tested here.

- **Cloudflare Tunnel (simplest).** Run the Docker image or `gunicorn web.wsgi:app` on a computer
  that stays on, install `cloudflared`, and point a tunnel at `http://localhost:8080`. Set
  `CT_PROXY=1` and `CT_BASE_URL=https://your-name.example.org`. No ports are opened on your
  network. Check that logins from different networks show different addresses (the lockout and
  the new-login alert depend on it); if every visitor shows the tunnel's address, the proxy
  headers are not reaching the app.
- **Cloudflare Worker + container.** Runs the same Docker image behind a Worker; see "Deploy as
  a Worker with a container" below. The container's disk is not kept when it stops, so it uses
  the D1 backend (never the SQLite file) and needs `CT_SECRET_KEY`; the site refuses to start
  on D1 without it.
- **E-mail from Cloudflare.** Cloudflare Email Sending (a beta at the time of writing) offers an
  SMTP endpoint: `CT_SMTP_HOST=smtp.mx.cloudflare.net`, `CT_SMTP_PORT=465`,
  `CT_SMTP_USER=api_token`, `CT_SMTP_PASSWORD=<an API token allowed to send e-mail>`, and a
  `CT_MAIL_FROM` on a domain you have set up for sending there. Check Cloudflare's current
  documentation; any other SMTP service works the same way. Keep these values in the
  environment (Tunnel host, `fly secrets`, or Cloudflare's secret store), never in a file in
  the repository.

## Deploy as a Worker with a container

Files: `wrangler.jsonc` (settings), `worker/index.js` (the Worker), `package.json`, and the
`Dockerfile` (the Flask site). The Worker starts the container, copies its settings and secrets
into the container's environment, replaces `X-Forwarded-For` with the visitor's real address
(the login lockout and new-login alerts need it) and forwards every request to port 8080.
Nothing here has run on Cloudflare yet: expect to fix small things on the first deploy.

Needs: the paid Workers plan, Node.js, and Docker running on the machine you deploy from (or
use Workers Builds with the GitHub repository).

1. Create the D1 database and the API token (see "Cloudflare D1" below).
2. In `wrangler.jsonc` replace `YOUR-ACCOUNT-ID`, `YOUR-D1-DATABASE-ID`, the `CT_MAIL_FROM`
   address and, after the first deploy, the `CT_BASE_URL` address (the `*.workers.dev` address
   that `wrangler deploy` prints, or your own domain).
3. `npm install`, then store the secrets (each command asks for the value):
   ```
   npx wrangler secret put CT_SECRET_KEY        # a long random value
   npx wrangler secret put CT_D1_API_TOKEN
   npx wrangler secret put CT_SMTP_PASSWORD     # only if e-mail is on
   npx wrangler secret put CT_INVITE_CODE       # optional
   ```
4. `npx wrangler deploy` builds the image, uploads it and starts the Worker. If the first visit
   shows an error, `npx wrangler tail` shows the container's log.
5. Change `CT_BASE_URL` to the final address if you had to guess it, and deploy again. Create
   the first account from your computer with the same `CT_D1_*` variables set:
   `python -m web.admin create-user NAME you@example.org`.

Notes: one container serves everybody (`max_instances` is 1) and goes to sleep after 20 minutes
without requests, so the first visit after a pause is slow. All data is in D1, so stopping or
replacing the container loses nothing. The container size is `instance_type` in `wrangler.jsonc`:
`basic` (1/4 vCPU, 1 GiB). Cloudflare's default, `lite`, has 1/16 vCPU, which makes every answer
and every wake-up about four times slower; memory is billed only while the container runs.

Speed: each response carries a `Server-Timing` header (browser developer tools, Network, a
request, Timing): `container` is the whole trip from the Worker, `app` the site's own time and
`db` the D1 statements. A Check from the quiz page gets only the quiz card back (`X-Quiz-Card`),
quizzes are parsed once per process, and mixed practice reuses the parsed decks.

Where it runs: `db` is part of `app`, and every D1 statement travels from the container to the
database. `npx wrangler d1 info <database name>` shows the database's `running_in_region`, and the
`app` entry of the header says where the container is. To keep them together, add
`"constraints": { "regions": ["ENAM"] }` (the database's region) to the container in
`wrangler.jsonc` and deploy.

The Dockerfile starts gunicorn with one worker and four threads to keep memory
low.

## Start page and the home site

The site's own `/` goes straight to the quizzes (and from there to the login page if needed).
The picture start page belongs to the main domain, `sinknuckle.org`, and is a separate site in
`home/`: plain files (`home/public/`) served by a Worker without code or container. Each
project gets its own subdomain and Worker, so the Case Trainer runs on `trainer.sinknuckle.org`.

- Change the page: edit `home/public/index.html` and `home/public/home.css`.
- Change the picture: replace `media/index.png` and run `python tools/make_landing_images.py`
  (it writes the phone, tablet and desktop sizes into `home/public/images/`).
- Deploy: `cd home` and `npx wrangler deploy`, or a Workers Build with root directory `home`
  (see `home/README.md`).

## Cloudflare D1 (database outside the container)

`web/d1.py` talks to D1 through Cloudflare's HTTP API. D1 is SQLite, so the SQL in
`web/repo.py` is the same for both backends; the site uses D1 as soon as the three `CT_D1_*`
variables are set, and the tables are created on first start.

1. Create the database: `npx wrangler d1 create case-trainer` (note its id), and find your
   account id on the Cloudflare dashboard.
2. Create an API token (dashboard, My Profile, API Tokens, custom token) with the permission
   *Account / D1 / Edit* for your account only.
3. Give the container these as secrets/environment (not in the repository):
   `CT_D1_ACCOUNT_ID`, `CT_D1_DATABASE_ID`, `CT_D1_API_TOKEN`, `CT_SECRET_KEY`,
   `CT_BASE_URL`, `CT_PROXY=1`, and the `CT_SMTP_*` / `CT_MAIL_FROM` values.
4. Admin commands work the same way: set the same variables and run `python -m web.admin ...`.

Things to know:

- Every database statement is one HTTPS request to Cloudflare, so a page takes a few of them
  (often 3 to 6) and is slower than with a local file. Statements are saved one by one; nothing
  in the site needs a multi-statement transaction.
- As far as I know the Cloudflare API limits one token to about 1,200 requests per 5 minutes.
  That is fine for a few users and would be the first limit to hit if the site grows. The
  next step is the Worker D1 binding described under "Faster: D1 through the Worker".
- Reads are retried on network or server errors, writes only on "too many requests", so a
  write is never sent twice by accident.
- The tests run the whole site through this code against a local stand-in for D1's API
  (`tests/fake_d1.py`): `CT_TEST_BACKEND=d1 python -m pytest tests`. That checks the code, not
  Cloudflare's service, so try the real thing with a test database first.
- D1 keeps its own backups ("Time Travel"); check what your plan includes and for how long.

### Static files from the edge

`wrangler.jsonc` publishes `web/static/` with the Worker (`assets`, `run_worker_first`), and
`worker/static.js` answers `/static/...` itself, so CSS, JavaScript and images never wake or load
the container. Pages link to them as `/static/x.css?v=<hash>` (see `_version_addresses` in
`web/__init__.py`): a changed file has a new address, so browsers and Cloudflare keep it for a
year. `/palette.css?v=...` is cached in the same way by the Worker (custom domain only; the
Cache API does nothing on `*.workers.dev`). The container still has its own copy of the files as
a fallback. Test with `node --test tests/worker_static.test.mjs`.

## Installing the site as an app

`/manifest.webmanifest` (web/pwa.py) plus the icons in `web/static/icons/` (drawn by
`python tools/make_icons.py`) make the site installable. iPhone / iPad: Safari, Share, **Add to
Home Screen**. Android and desktop Chrome: menu, **Install app**. It then opens in its own window
without browser controls and starts at `/quizzes`. There is no service worker on purpose (no
offline copies that could go stale after a deploy). iOS has no back button in this mode, so use
the in-page menu and "Back to menu". To change the icon, edit `tools/make_icons.py` and run it.

## Logs, housekeeping and backups

- **Logs:** `observability` in `wrangler.jsonc` turns on Workers Logs (dashboard: Workers & Pages,
  case-trainer, Observability). `head_sampling_rate` 0.25 keeps a quarter of the requests, so a
  flood cannot also become a big logging bill; use 1 while hunting a bug. Logs are billed like
  other usage once past the included amount.
- **Housekeeping:** a cron trigger runs `worker/cleanup.js` daily at 07:17 UTC. It deletes
  login attempts older than two days, expired tokens and rounds abandoned for 30 days, through
  the D1 binding, so the container stays asleep. Users and history are never touched. The
  result is logged as `cleanup: {...}`. Test: `node --test tests/worker_cleanup.test.mjs`.
- **Backups:** D1 keeps its own point-in-time history ("Time Travel"; how far back depends on
  the plan, see `npx wrangler d1 time-travel info sinknuckle_db`). For a copy of your own, run
  `scripts\backup_d1.bat` (needs `npx wrangler login` once). The file has password hashes and
  e-mail addresses: keep it private; `backups/` is in `.gitignore`.

## Cost and abuse

- Cloudflare's DDoS protection is automatic. For ordinary web floods the paid parts are the
  Worker requests and D1 reads/writes that get through, so the first defences are the ones that
  stop requests early: Turnstile, a rate-limiting rule on `/login`, `/register` and `/forgot`,
  and Bot Fight Mode.
- `max_instances: 1` caps the container at one instance, so its cost has an upper limit.
- Set a spending limit: dashboard, Billing, **Spend Management**: a limit for Workers (and for
  Durable Objects) that blocks new requests when reached (visitors then see error 1103), plus an
  email alert at a lower amount. It is a safety net, not an exact maximum. Budget alerts only email.

## Turnstile

Turnstile is Cloudflare's free check that a visitor is a person, without puzzles for most
people. Set it up:

1. Dashboard, **Turnstile**, add a widget for your domain (type: Managed). Copy the **site key**
   and **secret key**.
2. Put the site key in `wrangler.jsonc` `vars`: `"CT_TURNSTILE_SITE_KEY": "0x4AAAA..."`.
3. Store the secret: `npx wrangler secret put CT_TURNSTILE_SECRET` (never in a file or here).
4. Commit and push (or deploy).

The widget then appears on login, registration and forgot-password, and the server checks the
answer with Cloudflare first; a missing or refused answer is a 400 that does not count as a
failed login. If Cloudflare cannot be reached the form is refused rather than skipped. For local
tests Cloudflare publishes dummy keys: site `1x00000000000000000000AA` (always passes) with secret
`1x0000000000000000000000000000000AA`. Add the container's outbound access to
`challenges.cloudflare.com` (the default allows it).

### Faster: D1 through the Worker

Instead of the REST API (a trip to api.cloudflare.com for every statement, often 100 ms or
more), the container can use the Worker's own D1 binding, which is a call inside the data centre.
`worker/d1-bridge.js` does this: the container sends the same JSON to `http://d1.worker`, an
address that exists only inside the container, and the Worker runs it through the binding `DB`.
To switch it on, in `wrangler.jsonc`:

1. add `"d1_databases": [{ "binding": "DB", "database_name": "case-trainer", "database_id": "..." }]`
   (the same id as `CT_D1_DATABASE_ID`; the `previews` environment needs its own entry), and
2. add `"CT_D1_API": "http://d1.worker"` to `vars` (and to the preview's `vars`).

To go back to the REST API, delete the `CT_D1_API` line. The API token stays set either way.
Needs a recent `@cloudflare/containers` (`npm update @cloudflare/containers`). Test the bridge with
`node --test tests/d1_bridge.test.mjs`.

## Not built yet (suggested order)

1. argon2id instead of scrypt (`pip install argon2-cffi`); passkeys later.
2. Per-user settings (everyone currently uses the server's `cfg.ini`).
4. Importing a desktop `history.json` into an account.
5. Regenerating recovery codes without switching two-factor off and on again.

## Tests

```
pip install pytest
python -m pytest tests                       # SQLite
CT_TEST_BACKEND=d1 python -m pytest tests    # the same tests through the D1 code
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

## Reading aloud

The speaker buttons use the voice of the visitor's device (`speechSynthesis` in the browser), so
nothing is sent anywhere and there is nothing to set up. A quiz has one next to the answer, once the
question is answered; quizzes whose text gives nothing away (identify the case, prepositions, verbs
and their case, reading) have it from the start. The results, the reference examples and the guide
have them too. *Read answers aloud* under Settings, Account plays every answer by itself, except
whole texts. What is read comes from `say()` of each quiz type (`casetrainer/aloud.py` fills the
blanks). Browsers without a voice do not show the buttons.

## Passkeys (Face ID, fingerprint or device PIN)

Users switch this on under Settings, Security (after their password) and then sign in on the login
page with *Sign in with a passkey*, below the password form. The password still works, but then a six-digit
code is e-mailed and asked for (once, valid 10 minutes), so that a stolen password is not a way
around the passkey. That needs a confirmed address: without one the password alone is enough, and the
Security tab says so. An e-mailed code does not open the admin pages. A passkey and
two-factor login exclude each other: the switch of one is locked, on the page and on the server,
until the other is off. Accounts that had both before keep both until they turn one off. Switching
passkeys off forgets all devices of the account. The site stores only each
device's public key, in the `passkeys` table; `web/passkey.py` does the checks with the `webauthn`
library from `web/requirements.txt`. A passkey sign-in skips the authenticator code, because the
device's own check (Face ID, fingerprint or device PIN) already proves who is there. Passkeys work only on
the `CT_BASE_URL` address, so a change of domain means the devices must be added again.

## Admin pages

`/admin/` (a menu entry that only admins see) controls the site while it runs. There are two roles:

| | Admin | Super user |
|---|---|---|
| Switch new registrations and logins on or off | yes | yes |
| Disable and enable ordinary users | yes | yes |
| Write notifications for all users, change, end and delete them | yes | yes |
| See the log of admin actions | yes | yes |
| Disable and enable admins | no | yes |
| Clear the learning data of one user or of everyone | no | yes |
| Delete an account (it must be disabled first) | no | yes |
| Send somebody an admin link by e-mail, or remove admin rights | no | yes |
| Lock the site for maintenance | no | yes |

- **First super user:** the role is given outside the site, so no page can hand it out. Deploy,
  open the site once (it adds the new columns), then run one of these:

  ```
  python -m web.admin make-super NAME
  npx wrangler d1 execute sinknuckle_db --remote --command "UPDATE users SET role='super' WHERE username='NAME'"
  ```

- **Extra sign-in:** the pages open only for a session that was started with a passkey or an
  authenticator code. An admin who used only the password is asked to log out and sign in again,
  and cannot add or remove passkeys until then. An admin who lost the device can
  be helped with `python -m web.admin disable-2fa NAME`.
- **Inviting an admin:** nobody becomes an admin on the site without opening a link sent by e-mail.
  It works once and for ten minutes (`TTL` in `web/mailing.py`). *Users*, *Invite an admin* takes
  any address; *Send admin link* on the page of an account uses the address of that account. If the
  address belongs to an account, its user opens the link, logs in and accepts. If not, the link
  leads to a form for a new account that is an admin from the start, also while registrations are
  off. The address counts as confirmed afterwards. The new admin is led to the
  Security tab, because the admin pages open only with a passkey or an authenticator app. The
  page lists the open links and can cancel them. A link also ends when a newer one goes to the same
  address, or when its sender is no longer a super user. Only the hash of a link is stored
  (table `invites`), every step is in the log, and a sender with a confirmed address gets a note
  when the link was used. An account without an address has to add one first. On a site that sends
  no e-mail, the page of an account has a *Make admin* button that works at once, and
  `python -m web.admin make-admin NAME` always does.
- **Confirmed address:** the admin pages stay closed for an admin whose e-mail address is missing or
  not confirmed, for example after removing or changing it. This does not apply to a super user, so
  that a mail problem cannot lock the owner out, nor to a site that sends no e-mail.
- **Disabled accounts** are logged out on their next request, and password, passkey and reset links
  stop working for them. Their data stays until a super user deletes the account.
- **Notifications** reach every user on the site itself (no e-mail, no push). Each one has a title, an
  optional text (web addresses become links, `**two stars**` make words bold), a kind (*News* or
  *Important*) and a time limit from 1 hour to 3 months, or *Until I end it*. It shows at the top of
  the page until the user closes it, important ones first and one at a time, but never during a quiz.
  The bell in the header counts the unread ones and opens the list, where users can mark them as
  read or unread, or delete them for themselves. When its time is up it disappears for everyone; the
  admin page keeps it, says how many users have read it, and can show it again.
  Reading them costs no extra database call: they come with the switches of the site, remembered
  for 20 seconds (`web/switches.py`), and what a user has read is a column of the user's own row.
- **Maintenance lock:** everyone but super users gets a "closed for maintenance" page (HTTP 503).
  The login page stays reachable for the super user. Images and styles are still served.
- **Locked out?** From outside the site: `python -m web.admin unlock-site`, `enable-user NAME`,
  `make-user NAME` (takes any role away), or with wrangler:
  `"DELETE FROM settings WHERE name='locked'"`. The site notices within 20 seconds.
- Clearing data and deleting accounts cannot be undone in the app. They ask for the admin's
  password and a typed confirmation. D1's own history (see "backups") is the only way back.

## Settings pages

Settings has four tabs: Account, Security, Accessibility and Data. Switches on Account and
Accessibility apply at once (`liveSettings` in `web/static/app.js`; without JavaScript the page
reloads). Everything that needs a password has its own page, so password managers do not offer to
fill something in when a tab opens.

The Accessibility tab (`web/access.py`) also works before login. Its settings are kept in a cookie
and, for logged-in users, in the column `users.access`, so they follow the account. The colour
choices are defined in `casetrainer/palettes.py` and written to `/palette.css` by `web/looks.py`;
`tests/test_palettes.py` checks their contrast and that they stay apart for each kind of colour
blindness. The desktop app offers the red-green choice only.

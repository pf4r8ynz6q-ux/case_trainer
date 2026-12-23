"""Admin tool: python -m web.admin create-user | reset-password | set-email | disable-2fa |
delete-user | list-users | make-super | make-admin | make-user | enable-user | unlock-site.

The last five are the way in when the admin pages (web/panel.py) cannot help: they name the first
super user, and they undo a lock or a disabled account from outside the site.
"""
import argparse
import getpass
import sys
from datetime import datetime, timezone

from web import auth, database_path, db, default_settings, passwords
from web.mailer import valid_address

COMMANDS = ["create-user", "reset-password", "set-email", "disable-2fa", "delete-user",
            "list-users", "make-super", "make-admin", "make-user", "enable-user", "unlock-site"]


def _password():
    """Ask twice for a password."""
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Again: "):
        sys.exit("The passwords differ.")
    return first


def _list(users):
    """Print every user: name, day created, e-mail state and two-factor state."""
    for row in users.list_all():
        email = (row["email"] or "-") + (" (confirmed)" if row["email_verified"] else "")
        print(row["username"], row["created"][:10], email,
              "2FA" if row["totp_enabled"] else "",
              row["role"] if row["role"] != "user" else "",
              "DISABLED" if row["disabled"] else "")


def _set_email(users, user, email):
    """Store an address the admin vouches for (it counts as confirmed)."""
    if email and not valid_address(email):
        sys.exit("That e-mail address does not look right.")
    other = users.by_email(email) if email else None
    if other and other["id"] != user["id"]:
        sys.exit("Another account already uses that address.")
    users.set_email(user["id"], email, verified=True)


def _change_password(users, args):
    """create-user or reset-password."""
    password = _password()
    account = users.by_name(args.username) or {"username": args.username, "email": args.value,
                                               "role": "user"}
    problem = passwords.problem(account, password)
    if problem:
        sys.exit(problem)
    if args.command == "create-user":
        if args.value and not valid_address(args.value):
            sys.exit("That e-mail address does not look right.")
        row = users.create(args.username, auth.hash_password(password),
                           datetime.now(timezone.utc).isoformat(), args.value)
        if args.value:
            users.set_email(row["id"], args.value, verified=True)
    else:
        users.set_password_by_name(args.username, auth.hash_password(password))


def _access(conn, args):
    """The commands about roles, disabled accounts and the site lock."""
    if args.command == "unlock-site":
        conn.execute("DELETE FROM settings WHERE name = 'locked'")
        done, target = "unlocked the site", ""
    elif args.command == "enable-user":
        conn.execute("UPDATE users SET disabled = 0 WHERE username = ?", (args.username,))
        done, target = "enabled", args.username
    else:
        role = args.command.removeprefix("make-")
        conn.execute("UPDATE users SET role = ? WHERE username = ?", (role, args.username))
        done, target = f"set the role {role} for", args.username
    conn.commit()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.open_repo(conn).admin.add_log(now, "command line", done, target)
    print(f"Done: {done} {target}".rstrip() + ".")


def _one_user(repo, user, args):
    """The commands that change one existing account."""
    users = repo.users
    if args.command == "delete-user":
        users.delete_by_name(args.username)
    elif args.command == "set-email":
        _set_email(users, user, args.value or "")
    elif args.command == "disable-2fa":
        users.set_totp(user["id"], None, False)
        repo.passkeys.delete_all(user["id"])
    else:
        _change_password(users, args)


def main(argv=None):
    """Run one admin command against the configured database."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("username", nargs="?")
    parser.add_argument("value", nargs="?", help="e-mail address (create-user, set-email)")
    args = parser.parse_args(argv)
    config = default_settings()
    if not config["D1"]:
        config["DATABASE"] = database_path()
    db.init_backend(config)
    conn = db.open_backend(config)
    repo = db.open_repo(conn)
    users = repo.users
    if args.command == "list-users":
        return _list(users)
    if args.command == "unlock-site":
        return _access(conn, args)
    if not args.username:
        sys.exit("Give a username.")
    user = users.by_name(args.username)
    if args.command == "create-user":
        return _change_password(users, args)
    if user is None:
        sys.exit("No such user.")
    if args.command.startswith("make-") or args.command == "enable-user":
        return _access(conn, args)
    return _one_user(repo, user, args)


if __name__ == "__main__":
    main()

"""Admin tool: python -m web.admin create-user | reset-password | set-email | disable-2fa |
delete-user | list-users."""
import argparse
import getpass
import sys
from datetime import datetime, timezone

from web import auth, database_path, db, default_settings
from web.mailer import valid_address

COMMANDS = ["create-user", "reset-password", "set-email", "disable-2fa", "delete-user",
            "list-users"]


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
              "2FA" if row["totp_enabled"] else "")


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
    problem = auth.password_problem(args.username, password)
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
    users = db.open_repo(db.open_backend(config)).users
    if args.command == "list-users":
        return _list(users)
    if not args.username:
        sys.exit("Give a username.")
    user = users.by_name(args.username)
    if args.command == "delete-user":
        return users.delete_by_name(args.username)
    if args.command != "create-user" and user is None:
        sys.exit("No such user.")
    if args.command == "set-email":
        return _set_email(users, user, args.value or "")
    if args.command == "disable-2fa":
        return users.set_totp(user["id"], None, False)
    return _change_password(users, args)


if __name__ == "__main__":
    main()

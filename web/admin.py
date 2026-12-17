"""Small admin tool: python -m web.admin create-user | reset-password | delete-user | list-users."""
import argparse
import getpass
import sys

from web import auth, database_path, db


def _password():
    """Ask twice for a password."""
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Again: "):
        sys.exit("The passwords differ.")
    return first


def main(argv=None):
    """Run one admin command against the configured database."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["create-user", "reset-password", "delete-user",
                                            "list-users"])
    parser.add_argument("username", nargs="?")
    args = parser.parse_args(argv)
    path = database_path()
    db.init_db(path)
    conn = db.connect(path)
    if args.command == "list-users":
        for row in conn.execute("SELECT username, created FROM users ORDER BY id"):
            print(row["username"], row["created"][:10])
        return
    if not args.username:
        sys.exit("Give a username.")
    if args.command == "delete-user":
        conn.execute("DELETE FROM users WHERE username = ?", (args.username,))
        conn.commit()
        return
    password = _password()
    problem = auth.password_problem(args.username, password)
    if problem:
        sys.exit(problem)
    if args.command == "create-user":
        auth.create_user(conn, args.username, password)
    else:
        conn.execute("UPDATE users SET pw_hash = ? WHERE username = ?",
                     (auth.hash_password(password), args.username))
        conn.commit()


if __name__ == "__main__":
    main()

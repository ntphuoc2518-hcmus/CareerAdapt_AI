"""Create an administrator account interactively without putting secrets in shell history."""
from __future__ import annotations

from contextlib import closing
import getpass
import re
import sqlite3

from backend.accounts import (
    _connect,
    _derive_unique_username,
    create_account,
    find_account_by_email,
    find_account_by_username,
    password_policy_failures,
    username_policy_failures,
)


def main() -> None:
    email = input("Admin email: ").strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise SystemExit("A valid email address is required.")
    if find_account_by_email(email) is not None:
        raise SystemExit(f"An account with email '{email}' already exists.")

    with closing(_connect()) as conn:
        default_username = _derive_unique_username(conn, email)
    raw_username = input(
        f"Username (4-24 chars: a-z, 0-9, ., _ — press Enter for '{default_username}'): "
    ).strip()
    username = raw_username.casefold() if raw_username else default_username
    failures = [f for f in username_policy_failures(username) if f != "reserved"]
    if failures:
        raise SystemExit(
            "Invalid username: must be 4-24 ASCII characters (a-z, 0-9, ., _), "
            "start with a letter, end with a letter or digit, and have no consecutive dots/underscores."
        )
    if find_account_by_username(username) is not None:
        raise SystemExit(f"Username '{username}' is already taken.")

    name = input("Full name: ").strip()
    if len(name) < 2 or len(name) > 100:
        raise SystemExit("Name must contain 2 to 100 characters.")

    password = getpass.getpass("Password (8+ characters, an uppercase letter and a special character): ")
    confirm = getpass.getpass("Confirm password: ")
    if password_policy_failures(password, email, name):
        raise SystemExit("Password needs at least 8 characters, one uppercase letter and one special character.")
    if password != confirm:
        raise SystemExit("Passwords do not match.")

    try:
        created = create_account(email, name, password, role="admin", username=username)
    except sqlite3.IntegrityError:
        raise SystemExit("An account with that email or username could not be created.")
    print(
        f"Administrator account created!\n"
        f"  Username : {created['username']}\n"
        f"  Email    : {created['email']}\n"
        f"  Full name: {created['full_name']}\n"
        f"Sign in at /login using Username '{created['username']}' and your password."
    )


if __name__ == "__main__":
    main()

"""Create or promote an NVAS administrator.

Public registration always creates the unprivileged "user" role, so the first
administrator has to be set up out of band. Run this from the backend folder
against the database in DATABASE_URL (local .env, or the Render shell):

    # Promote a user who already registered through the website
    python -m app.create_admin alice

    # Create a brand-new admin account (password is prompted, never echoed)
    python -m app.create_admin alice --email alice@example.com --full-name "Alice A."

    # Non-interactive (e.g. a deploy script): read the password from the environment
    NVAS_ADMIN_PASSWORD=... python -m app.create_admin alice --email alice@example.com

    # Demote an admin back to a normal user
    python -m app.create_admin alice --demote

    # Forgotten password: set a new one (prompted) and make sure alice is an admin
    python -m app.create_admin alice --reset-password
"""

import argparse
import getpass
import os
import sys

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.schemas.auth import RegisterRequest
from app.services.auth import hash_password
from app.models.user import User

PASSWORD_ENV_VAR = "NVAS_ADMIN_PASSWORD"
# Same limits as RegisterRequest.password in app/schemas/auth.py.
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128


class AdminSetupError(Exception):
    """A problem the operator needs to fix; printed without a traceback."""


def make_admin(
    db: Session,
    username: str,
    email: str | None = None,
    password: str | None = None,
    full_name: str | None = None,
) -> str:
    """Promote `username` to admin, creating the account if `email` is given.

    Returns "promoted", "created" or "unchanged".
    """
    user = db.query(User).filter(User.username == username).first()

    if user is not None:
        if user.role == "admin":
            return "unchanged"
        user.role = "admin"
        db.commit()
        return "promoted"

    if not email:
        raise AdminSetupError(
            f"No user named '{username}' exists. Register on the website first, "
            "or pass --email to create the account here."
        )
    if password is None:
        raise AdminSetupError("A password is required to create a new account.")

    # Same rules as public registration (username format, password length).
    try:
        request = RegisterRequest(
            username=username, email=email, password=password, full_name=full_name
        )
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
        )
        raise AdminSetupError(f"Invalid account details: {problems}") from None

    if db.query(User).filter(User.email == request.email).first():
        raise AdminSetupError(f"The email '{request.email}' is already in use.")

    db.add(
        User(
            username=request.username,
            email=request.email,
            full_name=request.full_name,
            hashed_password=hash_password(request.password),
            role="admin",
        )
    )
    db.commit()
    return "created"


def demote_admin(db: Session, username: str) -> str:
    """Set `username` back to the normal "user" role. Returns "demoted" or "unchanged"."""
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise AdminSetupError(f"No user named '{username}' exists.")
    if user.role != "admin":
        return "unchanged"
    user.role = "user"
    db.commit()
    return "demoted"


def reset_password(db: Session, username: str, password: str) -> str:
    """Set a new password for an existing account and make sure it's an admin.

    For an admin who has forgotten their password: the app has no email-based
    reset, so this is done by someone with database access. Returns "reset".
    """
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise AdminSetupError(f"No user named '{username}' exists.")

    # Same password rules as public registration.
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise AdminSetupError(
            f"Password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
        )

    user.hashed_password = hash_password(password)
    user.role = "admin"
    db.commit()
    return "reset"


def _read_password() -> str:
    from_env = os.getenv(PASSWORD_ENV_VAR)
    if from_env:
        return from_env
    if not sys.stdin.isatty():
        raise AdminSetupError(
            f"No terminal to prompt for a password; set {PASSWORD_ENV_VAR} instead."
        )
    first = getpass.getpass("Password (min 12 characters): ")
    if first != getpass.getpass("Confirm password: "):
        raise AdminSetupError("Passwords did not match.")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.create_admin",
        description="Create or promote an NVAS administrator account.",
    )
    parser.add_argument("username")
    parser.add_argument("--email", help="create the account with this email if it doesn't exist")
    parser.add_argument("--full-name", help="full name for a newly created account")
    parser.add_argument("--demote", action="store_true", help="remove admin rights instead")
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="set a new password for an existing account (and make it an admin)",
    )
    args = parser.parse_args(argv)

    # Imported here so `--help` works without a database configured.
    from app.database.base import Base
    from app.database.db import SessionLocal, engine

    # Make sure the users table exists on a fresh database (the API does the same at startup).
    Base.metadata.create_all(bind=engine, tables=[User.__table__])

    db = SessionLocal()
    try:
        if args.reset_password:
            if not db.query(User).filter(User.username == args.username).first():
                raise AdminSetupError(f"No user named '{args.username}' exists.")
            outcome = reset_password(db, args.username, _read_password())
            messages = {
                "reset": f"New password set for '{args.username}', who is an administrator.",
            }
        elif args.demote:
            outcome = demote_admin(db, args.username)
            messages = {
                "demoted": f"'{args.username}' is no longer an administrator.",
                "unchanged": f"'{args.username}' was not an administrator; nothing changed.",
            }
        else:
            needs_password = args.email and not db.query(User).filter(
                User.username == args.username
            ).first()
            password = _read_password() if needs_password else None
            outcome = make_admin(db, args.username, args.email, password, args.full_name)
            messages = {
                "created": f"Created administrator account '{args.username}'.",
                "promoted": f"'{args.username}' is now an administrator.",
                "unchanged": f"'{args.username}' is already an administrator; nothing changed.",
            }
        print(messages[outcome])
        return 0
    except AdminSetupError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

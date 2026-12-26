"""Provision a new local staff account without changing existing accounts."""
from argparse import ArgumentParser
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import Registration, hasher
from .database import engine
from .models import User


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["ADMIN", "ORGANISER"])
    parser.add_argument("email")
    args = parser.parse_args()
    if engine.url.host not in ("127.0.0.1", "localhost") or engine.url.database != "ticketflow":
        parser.error("This command is for the local ticketflow database only")
    password = getpass("New password (8–128 characters): ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")
    data = Registration(name=args.role.title(), email=args.email, password=password)
    with Session(engine) as db, db.begin():
        email = data.email.lower()
        if db.scalar(select(User.id).where(User.email == email)):
            parser.error("Email already registered")
        db.add(User(email=email, name=data.name, role=args.role, account_status="ACTIVE",
                    password_hash=hasher.hash(password)))
    print("Staff account created.")


if __name__ == "__main__":
    main()

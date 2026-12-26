"""Local-only provisioning. Never grant privileges via a public sign-up."""

from app.main import User, Session, engine, select, hasher, record, Registration
from getpass import getpass


def create(email, password):
    data = Registration(email=email, password=password, name="Administrator")
    with Session(engine) as db:
        if db.scalar(select(User).filter_by(email=data.email.lower())):
            raise SystemExit("Account already exists. Use a new address.")
        u = User(
            email=data.email.lower(),
            name=data.name,
            password_hash=hasher.hash(password),
            role="admin",
        )
        db.add(u)
        record(db, u, "create administrator", u.email)


if __name__ == "__main__":
    create(input("New administrator email: ").strip(), getpass("Password (8+ characters): "))
    print("Administrator created.")

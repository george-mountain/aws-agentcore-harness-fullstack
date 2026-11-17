"""Account administration inside the backend container; no public registration."""
import argparse
import getpass
from sqlalchemy import select
from .auth import hash_password
from .db import Session, User

def main():
    parser = argparse.ArgumentParser(description='Create an account or reset its password.')
    parser.add_argument('email')
    args = parser.parse_args()
    password = getpass.getpass('New password (12+ characters): ')
    if len(password) < 12 or password != getpass.getpass('Repeat password: '):
        raise SystemExit('Password too short or confirmation does not match.')
    with Session.begin() as db:
        email = args.email.strip().lower()
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            db.add(User(email=email, password_hash=hash_password(password)))
        else:
            user.password_hash = hash_password(password)
    print('Account saved. Existing signed-in sessions expire within 8 hours.')

if __name__ == '__main__':
    main()

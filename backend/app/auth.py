import base64
import hashlib
import hmac
import secrets
import time
import jwt
from fastapi import HTTPException, Request
from .config import settings
from .db import Session, User

COOKIE = 'harness_session'


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    result = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600_000)
    return base64.b64encode(salt + result).decode()


def verify_password(password: str, encoded: str) -> bool:
    raw = base64.b64decode(encoded)
    actual = hashlib.pbkdf2_hmac('sha256', password.encode(), raw[:16], 600_000)
    return hmac.compare_digest(actual, raw[16:])


def make_token(user_id: str) -> str:
    return jwt.encode({'sub': user_id, 'iat': int(time.time()),
                       'exp': int(time.time()) + 8 * 3600,
                       'aud': 'harness-ui', 'iss': 'harness-api'},
                      settings().app_secret, algorithm='HS256')


def current_user(request: Request) -> User:
    try:
        claims = jwt.decode(request.cookies.get(COOKIE, ''), settings().app_secret,
                            algorithms=['HS256'], audience='harness-ui', issuer='harness-api',
                            options={'require': ['sub', 'exp', 'iat']})
        with Session() as db:
            user = db.get(User, claims['sub'])
        if user is None:
            raise ValueError('Missing user')
        return user
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(401, 'Please sign in') from None

"""Account endpoints and reusable authorization dependencies."""
import os
import secrets
from collections import deque
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import engine
from .models import RefreshSession, User

router = APIRouter(prefix="/api")
SECRET = os.environ["JWT_SECRET"]
if len(SECRET.encode()) < 32:
    raise RuntimeError("Configure JWT_SECRET with a fresh random key of at least 32 bytes.")
ORIGIN = os.getenv("WEB_ORIGIN", "http://127.0.0.1:5173").rstrip("/")
COOKIE = "ticketflow_refresh"
COOKIE_PATH = "/api/auth"
ISSUER, AUDIENCE = "ticketflow-api", "ticketflow-web"
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe())
attempts = {}
attempt_lock = Lock()


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    mobile: str | None = Field(default=None, pattern=r"^\+?[0-9]{7,15}$")
    city: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    bio: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)] | None = None
    interests: list[Literal["Music", "Comedy", "Sports", "Theatre", "Festival"]] = Field(
        default_factory=list, max_length=5)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=254)
    password: SecretStr = Field(min_length=8, max_length=128)


class Registration(Profile, Credentials):
    pass


def database():
    with Session(engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(database)]


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def check_origin(request: Request):
    if request.headers.get("origin") != ORIGIN:
        raise HTTPException(403, "Untrusted request origin")


def throttle(request: Request):
    key = request.client.host if request.client else "unknown"
    rate_limit(key)


def rate_limit(key, *, limit=15):
    # Single API process for the MVP. Limit attempts per key per minute.
    with attempt_lock:
        cutoff = monotonic() - 60
        for address in list(attempts):
            if attempts[address][-1] <= cutoff:
                del attempts[address]
        times = attempts.setdefault(key, deque())
        while times and times[0] <= cutoff:
            times.popleft()
        if len(times) >= limit:
            raise HTTPException(429, "Too many attempts. Try again in a minute.")
        times.append(monotonic())


def profile(user):
    return {"email": user.email, "name": user.name, "mobile": user.phone, "role": user.role,
            "city": user.city, "bio": user.bio, "interests": user.interests or []}


def active(user):
    if not user or user.account_status != "ACTIVE":
        raise HTTPException(403, "Account unavailable")
    return user


def digest(value):
    return sha256(value.encode()).digest()


def issue(db, user, session, response):
    raw = secrets.token_urlsafe(48)
    session.token_digest = digest(raw)
    db.flush()
    issued = datetime.now(UTC)
    token = jwt.encode({
        "sub": str(user.id), "sid": session.public_code,
        "iat": issued, "exp": issued + timedelta(minutes=15),
        "iss": ISSUER, "aud": AUDIENCE,
    }, SECRET, algorithm="HS256")
    db.commit()
    response.set_cookie(
        COOKIE, raw, httponly=True, secure=ORIGIN.startswith("https://"),
        samesite="strict", path=COOKIE_PATH,
        max_age=max(0, int((session.expires_at - now()).total_seconds())),
    )
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": token, "token_type": "bearer", "user": profile(user)}


def current_user(db: DB, auth: Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]):
    denied = HTTPException(401, "Sign in again", headers={"WWW-Authenticate": "Bearer"})
    if not auth:
        raise denied
    try:
        claims = jwt.decode(
            auth.credentials, SECRET, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE,
            options={"require": ["exp", "iat", "sub", "sid", "iss", "aud"]},
        )
    except jwt.InvalidTokenError:
        raise denied from None
    # Release the connection in this worker. A later sync dependency may be
    # queued behind workers that are themselves waiting for a pool slot.
    try:
        user = db.scalar(select(User).join(RefreshSession).where(
            User.id == int(claims["sub"]), RefreshSession.public_code == claims["sid"],
            RefreshSession.revoked_at.is_(None), RefreshSession.expires_at > now(),
        ))
        if not user:
            raise denied
        return active(user)
    finally:
        db.close()


def require_roles(*roles):
    def authorize(user: User = Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "Permission denied")
        return user
    return authorize


def create_customer(data, db):
    user = User(name=data.name, phone=data.mobile, email=data.email.lower(),
                city=data.city, bio=data.bio, interests=list(dict.fromkeys(data.interests)),
                password_hash=hasher.hash(data.password.get_secret_value()),
                role="CUSTOMER", account_status="ACTIVE")
    db.add(user)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        if error.orig.args[0] == 1062:
            raise HTTPException(409, "Email already registered") from None
        raise
    return user


@router.post("/auth/register", status_code=201, dependencies=[Depends(throttle)])
def register(data: Registration, db: DB):
    user = create_customer(data, db)
    db.commit()
    return profile(user)


def start_session(user, db, response):
    session = RefreshSession(user_id=user.id, expires_at=now() + timedelta(days=7))
    db.add(session)
    return issue(db, user, session, response)


@router.post("/auth/signup", status_code=201, dependencies=[Depends(check_origin), Depends(throttle)])
def signup(data: Registration, db: DB, response: Response):
    return start_session(create_customer(data, db), db, response)


@router.post("/auth/login", dependencies=[Depends(check_origin), Depends(throttle)])
def login(data: Credentials, db: DB, response: Response):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    try:
        hasher.verify(user.password_hash if user else dummy_hash, data.password.get_secret_value())
    except (VerificationError, InvalidHashError):
        raise HTTPException(401, "Invalid email or password") from None
    active(user)
    return start_session(user, db, response)


def lock_session(request, db):
    raw = request.cookies.get(COOKIE)
    if raw:
        return db.scalar(select(RefreshSession).where(
            RefreshSession.token_digest == digest(raw),
            RefreshSession.revoked_at.is_(None),
        ).with_for_update())


@router.post("/auth/refresh", dependencies=[Depends(check_origin)])
def refresh(request: Request, db: DB, response: Response):
    session = lock_session(request, db)
    if not session or session.expires_at <= now():
        raise HTTPException(401, "Session expired")
    user = active(db.get(User, session.user_id))
    return issue(db, user, session, response)


@router.post("/auth/logout", status_code=204, dependencies=[Depends(check_origin)])
def logout(request: Request, db: DB, response: Response):
    session = lock_session(request, db)
    if session:
        session.revoked_at = now()
        db.commit()
    response.delete_cookie(COOKIE, path=COOKIE_PATH, secure=ORIGIN.startswith("https://"),
                           httponly=True, samesite="strict")


@router.get("/users/me")
def me(user: User = Depends(current_user)):
    return profile(user)


@router.put("/users/me")
def update_profile(data: Profile, db: DB, user: User = Depends(current_user)):
    db.add(user)
    user.name = data.name
    if "mobile" in data.model_fields_set:
        user.phone = data.mobile
    if "city" in data.model_fields_set:
        user.city = data.city or None
    if "bio" in data.model_fields_set:
        user.bio = data.bio or None
    if "interests" in data.model_fields_set:
        user.interests = list(dict.fromkeys(data.interests))
    db.commit()
    return profile(user)

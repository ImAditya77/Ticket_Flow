import os
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, Depends
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app import auth
from app.database import engine
from app.main import app
from app.models import User

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.getenv("MYSQL_DATABASE", "").endswith("_test")
                       or not engine.url.database.endswith("_test"), reason="Requires test DB"),
]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    with engine.connect() as connection, connection.begin() as transaction:
        def override():
            with Session(connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
                yield db

        test_app = FastAPI()


        @test_app.get("/staff")
        def staff(user=Depends(auth.require_roles("ADMIN", "ORGANISER"))):
            return user.role

        test_app.mount("/", app)
        app.dependency_overrides[auth.database] = override
        test_app.dependency_overrides[auth.database] = override
        auth.attempts.clear()
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app),
                                         base_url=auth.ORIGIN, headers={"Origin": auth.ORIGIN}) as api:
                yield api, connection
        finally:
            app.dependency_overrides.pop(auth.database)
            transaction.rollback()


async def test_account_lifecycle(client):
    api, conn = client
    creds = {"email": f"{uuid4().hex}@Example.com", "password": "Demo password 45"}
    data = dict(creds, name="Test Customer", mobile="9876543210")
    register = "/api/auth/register"
    login = "/api/auth/login"
    refresh = "/api/auth/refresh"
    me = "/api/users/me"
    assert (await api.post(register, json=dict(data, role="ADMIN"))).status_code == 422
    result = await api.post(register, json=data)
    assert result.status_code == 201 and result.json()["role"] == "CUSTOMER"
    assert result.json()["email"] == creds["email"].lower()
    assert (await api.post(register, json=data)).status_code == 409
    assert (await api.post(login, json=dict(creds, password="wrong-password"))).status_code == 401
    result = await api.post(login, json=creds)
    assert result.status_code == 200
    assert "HttpOnly" in result.headers["set-cookie"]
    token = result.json()["access_token"]
    with Session(conn, join_transaction_mode="create_savepoint") as db:
        bearer = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        assert auth.current_user(db, bearer).email == creds["email"].lower()
        assert not db.in_transaction()
    headers = {"Authorization": f"Bearer {token}"}
    assert (await api.get(me)).status_code == 401
    assert (await api.get(me, headers=headers)).status_code == 200
    assert (await api.get("/staff", headers=headers)).status_code == 403
    assert (await api.put(me, headers=headers, json={"name": "New", "role": "ADMIN"})).status_code == 422
    updated = await api.put(me, headers=headers, json={"name": "New", "mobile": None})
    assert updated.json()["name"] == "New" and updated.json()["mobile"] is None
    assert (await api.get(me, headers=headers)).json()["name"] == "New"
    old = api.cookies[auth.COOKIE]
    assert (await api.post(refresh, headers={"Origin": "https://other.example"})).status_code == 403
    assert (await api.post(refresh)).status_code == 200
    assert api.cookies[auth.COOKIE] != old
    assert (await api.post(refresh, headers={"Cookie": f"{auth.COOKIE}={old}"})).status_code == 401
    target = User.__table__.update().where(User.email == creds["email"].lower())
    conn.execute(target.values(role="ORGANISER"))
    assert (await api.get("/staff", headers=headers)).status_code == 200
    conn.execute(target.values(account_status="SUSPENDED"))
    assert (await api.get(me, headers=headers)).status_code == 403
    assert (await api.post(refresh)).status_code == 403
    conn.execute(target.values(account_status="ACTIVE"))
    assert (await api.post("/api/auth/logout")).status_code == 204
    assert auth.COOKIE not in api.cookies
    assert (await api.get(me, headers=headers)).status_code == 401
    assert (await api.post(refresh)).status_code == 401


async def test_signup_profile_and_returning_customer(client):
    api, _ = client
    data = {"name": " New Customer ", "email": f"{uuid4().hex}@example.com", "password": "Demo pass 123"}
    signup = "/api/auth/signup"
    assert (await api.post(signup, json=data, headers={"Origin": "https://other.example"})).status_code == 403
    created = await api.post(signup, json=data)
    assert created.status_code == 201 and auth.COOKIE in api.cookies
    assert created.json()["user"]["name"] == "New Customer"
    assert (await api.post(signup, json=data)).status_code == 409
    headers = {"Authorization": "Bearer " + created.json()["access_token"]}
    fields = dict(name="Customer", city="Lucknow", bio="Live music", interests=["Music", "Comedy"])
    async def save(**changes):
        return await api.put("/api/users/me", headers=headers, json={**fields, **changes})
    assert (await save(city="x"*81)).status_code == 422
    assert (await save(interests=["Other"])).status_code == 422
    assert (await save()).status_code == 200
    assert (await api.post("/api/auth/logout")).status_code == 204
    login = await api.post("/api/auth/login", json={"email": data["email"], "password": data["password"]})
    assert fields.items() <= login.json()["user"].items()
    headers["Authorization"] = "Bearer " + login.json()["access_token"]
    assert (await save(city=None, interests=[])).json()["city"] is None
    assert (await api.post("/api/auth/refresh")).json()["user"]["interests"] == []


async def test_validation_and_rate_limit(client):
    api, _ = client
    result = await api.post("/api/auth/login", json={"email": "bad", "password": "private"})
    assert result.status_code == 422 and "private" not in result.text
    for _ in range(16):
        result = await api.post("/api/auth/login", json={})
    assert result.status_code == 429

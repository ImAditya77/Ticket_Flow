import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app import main


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(anyio_backend):
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as session:
        yield session


@pytest.mark.anyio
async def test_ready(monkeypatch, client):
    monkeypatch.setattr(main, "check_database", lambda: None)
    response = await client.get("/api/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


@pytest.mark.anyio
async def test_database_failure(monkeypatch, client):
    def fail():
        raise OperationalError(None, None, Exception("private connection details"))

    monkeypatch.setattr(main, "check_database", fail)
    assert (await client.get("/api/health")).status_code == 200
    response = await client.get("/api/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}

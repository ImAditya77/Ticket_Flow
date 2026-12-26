import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth
from app.database import engine
from app.main import app
from app.models import Event, User
from app.seed import SHOWS

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.getenv("MYSQL_DATABASE", "").endswith("_test")
                       or not engine.url.database.endswith("_test"), reason="Requires test DB"),
]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def api():
    with engine.connect() as connection, connection.begin() as transaction:
        # Keep the catalogue test independent of the original seed date.
        start = datetime.now(UTC).replace(tzinfo=None) + timedelta(days=10)
        for offset, code in enumerate(SHOWS):
            showtime = start + timedelta(days=offset)
            connection.execute(Event.__table__.update().where(Event.public_code == code).values(
                starts_at=showtime, sales_close_at=showtime - timedelta(hours=1)))

        def override():
            with Session(connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
                yield db

        def act_as(name):
            with Session(connection) as db:
                user = db.scalar(select(User).where(User.email == f"{name}@ticketflow.example"))
                db.expunge(user)
            app.dependency_overrides[auth.current_user] = lambda: user
            return user

        app.dependency_overrides[auth.database] = override
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://test/api/") as client:
                yield client, act_as
        finally:
            app.dependency_overrides.clear()
            transaction.rollback()


async def test_public_catalogue(api):
    client, _ = api
    page = (await client.get("events", params={"limit": 1, "q": "Lucknow Live"})).json()
    assert page["next_cursor"]
    first = page["items"][0]
    more = (await client.get("events", params={"cursor": page["next_cursor"]})).json()
    assert first["id"] not in [event["id"] for event in more["items"]]
    code = first["id"]
    assert (await client.get(f"events/{code}")).json()["tiers"]
    seats = (await client.get(f"events/{code}/seats")).json()
    assert all("reservation_id" not in seat for seat in seats)
    assert len([s for s in seats if s["status"] == "AVAILABLE"]) == first["available"]
    assert (await client.get("manage/events")).status_code == 401


async def test_moderation(api):
    client, act = api
    act("customer1")
    assert (await client.get("venues")).status_code == 403
    act("organiser")
    venue = await client.post("venues", json={
        "name": "Riverbank", "city": "Pune",
        "rows": [{"section": "East", "label": "C", "count": 4, "aisle_after": 2}],
    })
    assert venue.status_code == 201
    vid = venue.json()["id"]
    seats = (await client.get(f"venues/{vid}/seats")).json()
    assert len(seats) == 4 and seats[1]["aisle"] != seats[2]["aisle"]
    start = (datetime.now(UTC) + timedelta(days=50)).replace(hour=22, minute=0)
    draft = dict(title="River test", description="Comedy by the river", category="Comedy",
                 venue_id=vid, starts_at=start.isoformat(),
                 sales_close_at=(start - timedelta(hours=1)).isoformat())
    result = await client.post("events", json=draft)
    assert result.status_code == 201, result.text
    code = result.json()["id"]
    path = f"events/{code}"
    assert (await client.get(path)).status_code == 404
    assert (await client.post(path + "/submit")).status_code == 409
    other = act("customer2")
    other.role = "ORGANISER"
    assert (await client.put(path, json=draft)).status_code == 404
    act("organiser")
    items = [dict(seat_id=s["seat_id"], price_paise=50000, tier="Gold", blocked=i == 0)
             for i, s in enumerate(seats)]
    assert (await client.put(path + "/inventory", json=items * 2)).status_code == 422
    assert (await client.put(path + "/inventory", json=items)).json()["capacity"] == 3
    assert (await client.post(path + "/submit")).status_code == 200
    review = f"admin/events/{code}/review"
    decision = {"decision": "REJECT", "reason": "Update title"}
    assert (await client.post(review, json=decision)).status_code == 403
    act("admin")
    assert (await client.post(review, json=decision)).json()["status"] == "REJECTED"
    act("organiser")
    assert (await client.put(path, json={**draft, "title": "River show"})).status_code == 200
    assert (await client.post(path + "/submit")).status_code == 200
    act("admin")
    decision = {"decision": "PUBLISH", "reason": "Approved"}
    assert (await client.post(review, json=decision)).json()["status"] == "PUBLISHED"
    assert (await client.put(path + "/inventory", json=items)).status_code == 409
    params = dict(city="Pune", category="Comedy", q="River show", max_price_paise=50000,
                  date=(start.date() + timedelta(days=1)).isoformat())
    assert (await client.get("events", params=params)).json()["items"][0]["id"] == code
    params["max_price_paise"] = 49999
    assert not (await client.get("events", params=params)).json()["items"]

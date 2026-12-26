import asyncio
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import reservations
from app.database import engine
from app.main import app
from app.models import Event, EventSeat, Reservation
from app.reservations import clock, expire_batch, inspect_hold, transaction
from tests.hold_fixture import overdue, scenario

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not engine.url.database.endswith("_test"), reason="Requires test DB"),
]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def demo():
    with scenario() as fixture:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test/api/reservations") as client:
            fixture.client = client
            yield fixture


def hold(demo, who, *numbers, key=None):
    headers = demo.headers[who].copy()
    if key:
        headers["Idempotency-Key"] = key
    return demo.client.post("http://test/api/reservations", headers=headers, json={
        "event_id": demo.code, "event_seat_ids": [demo.seats[n] for n in numbers]})


async def test_independent_and_atomic(demo):
    first, second = await asyncio.gather(hold(demo, 0, 10), hold(demo, 1, 11))
    assert first.status_code == second.status_code == 201
    with Session(engine) as db:
        assert set(db.scalars(select(Reservation.customer_id).where(
            Reservation.event_id == demo.event_id))) == set(demo.users)
    conflict = await hold(demo, 1, 7, 8, 9, 10, key="another")
    assert conflict.status_code == 409 and conflict.json()["detail"]["seats"] == ["A10"]
    with Session(engine) as db:
        assert all(db.get(EventSeat, demo.seats[n]).status == "AVAILABLE" for n in (7, 8, 9))


async def test_idempotency_and_ownership(demo):
    assert (await hold(demo, 0, 1, 1)).status_code == 422
    first, other = await asyncio.gather(hold(demo, 0, 10, 11), hold(demo, 0, 11, 10))
    assert first.status_code == other.status_code == 201
    data = first.json()
    assert data["total_paise"] == 510000 and data["id"] == other.json()["id"]
    # Either client may have won. The replay reports a later database clock.
    created = min(datetime.fromisoformat(r.json()["server_time"]) for r in (first, other))
    assert datetime.fromisoformat(data["expires_at"]) - created == timedelta(minutes=5)
    assert (await hold(demo, 0, 12)).json()["detail"] == "KEY_REUSED"
    path = data["id"]
    assert (await demo.client.get(path)).status_code == 401
    assert (await demo.client.delete(path, headers=demo.headers[1])).status_code == 404
    for _ in range(2):
        response = await demo.client.delete(path, headers=demo.headers[0])
        assert response.json()["status"] == "RELEASED"
    with Session(engine) as db:
        assert all(db.get(EventSeat, demo.seats[n]).version == 2 for n in (10, 11))


async def test_expiry_and_repeated_cleanup(demo):
    code = (await hold(demo, 0, 3, 4)).json()["id"]
    overdue(code)
    expire_batch()
    expire_batch()
    assert (await demo.client.get(code, headers=demo.headers[0])).json()["status"] == "EXPIRED"
    with Session(engine) as db:
        for n in (3, 4):
            row = db.get(EventSeat, demo.seats[n])
            assert row.status == "AVAILABLE" and row.version == 2


async def test_reclaim_and_stale_worker(demo):
    code = (await hold(demo, 0, 1, 2)).json()["id"]
    overdue(code)
    result = await hold(demo, 1, 2)
    assert result.status_code == 201
    transaction(lambda db: inspect_hold(db, code))
    with Session(engine) as db:
        assert db.get(EventSeat, demo.seats[1]).status == "AVAILABLE"
        seat = db.get(EventSeat, demo.seats[2])
        assert seat.status == "RESERVED" and seat.version == 3
        assert db.get(Reservation, seat.reservation_id).customer_id == demo.users[1]


async def test_expiry_races_rebooking(demo):
    code = (await hold(demo, 0, 5, 6)).json()["id"]
    overdue(code)
    _, result = await asyncio.gather(asyncio.to_thread(expire_batch), hold(demo, 1, 5, 6))
    assert result.status_code == 201
    with Session(engine) as db:
        for number in (5, 6):
            seat = db.get(EventSeat, demo.seats[number])
            assert seat.version == 3
            assert db.get(Reservation, seat.reservation_id).public_code == result.json()["id"]


async def test_sales_cutoff(demo):
    with Session(engine) as db, db.begin():
        db.execute(update(Event).where(Event.id == demo.event_id).values(
            sales_close_at=clock(db) + timedelta(minutes=4)))
    assert (await hold(demo, 0, 10)).json()["detail"] == "SALES_CLOSED"


async def test_deadline_is_exclusive(demo, monkeypatch):
    data = (await hold(demo, 0, 1)).json()
    deadline = datetime.fromisoformat(data["expires_at"]).replace(tzinfo=None)
    monkeypatch.setattr(reservations, "clock", lambda db: deadline)
    result = await demo.client.get(data["id"], headers=demo.headers[0])
    assert result.json()["status"] == "EXPIRED"


async def test_price_snapshot_and_foreign_seats(demo):
    with scenario() as other:
        bad = await demo.client.post("http://test/api/reservations", headers=demo.headers[0],
                                     json={"event_id": demo.code, "event_seat_ids": [other.seats[10]]})
        assert bad.status_code == 422
    data = (await hold(demo, 0, 10)).json()
    with Session(engine) as db, db.begin():
        db.get(EventSeat, demo.seats[10]).price_paise = 1
    restored = (await demo.client.get(data["id"], headers=demo.headers[0])).json()
    assert restored["items"][0]["price_paise"] == 250000
    assert restored["total_paise"] == data["total_paise"]

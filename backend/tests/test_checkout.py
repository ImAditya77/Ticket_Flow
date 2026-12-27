import asyncio
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import reservations
from app.database import engine
from app.main import app
from app.bookings import credential
from app.models import Booking, Event, EventSeat, Payment, Reservation, Ticket, User
from tests.hold_fixture import scenario

pytestmark = [pytest.mark.anyio, pytest.mark.skipif(
    not engine.url.database.endswith("_test"), reason="Requires test DB")]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def sale():
    with scenario() as demo:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test/api/") as client:
            demo.client = client
            demo.ids = [demo.seats[10], demo.seats[11]]
            demo.hold = (await client.post("reservations", headers=demo.headers[0], json={
                "event_id": demo.code, "event_seat_ids": demo.ids})).json()
            yield demo


def pay(sale, key="pay", outcome="SUCCESS", user=0):
    return sale.client.post("bookings/confirm", headers={
        **sale.headers[user], "Idempotency-Key": key}, json={
        "reservation_id": sale.hold["id"], "simulation": outcome})


def attempts(sale):
    with Session(engine) as db:
        hold = db.scalar(select(Reservation).where(Reservation.event_id == sale.event_id))
        return [p.status for p in db.scalars(select(Payment).where(
            Payment.reservation_id == hold.id).order_by(Payment.id))]


async def test_parallel_confirmation_and_owner_access(sale):
    with Session(engine) as db, db.begin():
        db.get(EventSeat, sale.ids[0]).price_paise = 1
    assert (await pay(sale, user=1)).status_code == 404
    results = await asyncio.gather(*(pay(sale, key) for key in ("a", "a", "a", "b")))
    data = results[0].json()
    assert all(r.status_code == 201 and r.json() == data for r in results)
    assert data["total_paise"] == 510000 and len(set(data["ticket_ids"])) == 2
    assert attempts(sale) == ["SUCCESS"]
    with Session(engine) as db:
        booking = db.scalars(select(Booking).where(Booking.event_id == sale.event_id)).one()
        assert len({t.token_digest for t in booking.tickets}) == 2
        for seat_id in sale.ids:
            seat = db.get(EventSeat, seat_id)
            assert seat.status == "BOOKED" and seat.booking_id == booking.id and seat.version == 2
    mine, other = sale.headers
    history = (await sale.client.get("bookings/me", headers=mine)).json()["items"]
    assert [t["id"] for t in history[0]["tickets"]] == data["ticket_ids"]
    assert not (await sale.client.get("bookings/me", headers=other)).json()["items"]
    path = "tickets/" + data["ticket_ids"][0]
    for suffix in ("", "/download"):
        assert (await sale.client.get(path + suffix, headers=other)).status_code == 404
    ticket = await sale.client.get(path, headers=mine)
    assert "<svg" in ticket.json()["qr_svg"]
    pdf = await sale.client.get(path + "/download", headers=mine)
    assert pdf.content.startswith(b"%PDF") and "no-store" in pdf.headers["cache-control"]


async def test_failed_attempt_replays_after_success(sale):
    failed = await pay(sale, outcome="FAILED")
    assert failed.json()["status"] == "FAILED"
    assert (await pay(sale)).status_code == 409
    assert attempts(sale) == ["FAILED"]
    assert (await pay(sale, "next")).json()["status"] == "CONFIRMED"
    assert (await pay(sale, outcome="FAILED")).json() == failed.json()
    assert attempts(sale) == ["FAILED", "SUCCESS"]


async def test_exact_deadline(sale, monkeypatch):
    deadline = datetime.fromisoformat(sale.hold["expires_at"]).replace(tzinfo=None)
    monkeypatch.setattr(reservations, "clock", lambda db: deadline)
    assert (await pay(sale)).status_code == 410
    assert attempts(sale) == []
    with Session(engine) as db:
        assert all(db.get(EventSeat, i).status == "AVAILABLE" for i in sale.ids)
        assert db.scalar(select(Ticket).where(Ticket.event_seat_id.in_(sale.ids))) is None


async def test_release_races_payment(sale):
    payment, release = await asyncio.gather(pay(sale), sale.client.delete(
        "reservations/" + sale.hold["id"], headers=sale.headers[0]))
    assert (payment.status_code, release.json()["status"], attempts(sale)) in [
        (201, "CONFIRMED", ["SUCCESS"]), (409, "RELEASED", [])]


def gate(sale, *, owns=True, hours=1):
    with Session(engine) as db, db.begin():
        db.get(User, sale.users[1]).role = "ORGANISER"
        event = db.get(Event, sale.event_id)
        if owns:
            event.organiser_id = sale.users[1]
        event.starts_at = reservations.clock(db) + timedelta(hours=hours)
        event.sales_close_at = event.starts_at


def scan(sale, ticket, who=1):
    return sale.client.post("tickets/validate", headers=sale.headers[who], json={
        "event_id": sale.code, "token": credential(ticket)})


def cancel(sale, booking, who=0):
    return sale.client.post("bookings/" + booking + "/cancel", headers=sale.headers[who])


async def test_two_gates_and_partial_use(sale):
    booking = (await pay(sale)).json()
    first, second = booking["ticket_ids"]
    gate(sale)
    outcomes = await asyncio.gather(scan(sale, first), scan(sale, first))
    assert sorted(r.status_code for r in outcomes) == [200, 409]
    assert (await cancel(sale, booking["booking_id"])).status_code == 409
    assert (await scan(sale, second)).json()["label"] == "A11"
    with Session(engine) as db:
        ticket = db.scalar(select(Ticket).where(Ticket.public_code == first))
        assert ticket.verified_by == sale.users[1] and ticket.used_at and ticket.status == "USED"
    stats = (await sale.client.get(f"events/{sale.code}/stats", headers=sale.headers[1])).json()
    assert stats["admitted"] == stats["sold"] == 2
    assert stats["sales_paise"] == 500000 and stats["fees_paise"] == 10000


async def test_cancel_resell_and_reject_previous_qr(sale):
    booking = (await pay(sale)).json()
    code, old = booking["booking_id"], booking["ticket_ids"][0]
    assert (await cancel(sale, code, 1)).status_code == 404
    gate(sale)
    first, second = await asyncio.gather(cancel(sale, code), cancel(sale, code))
    assert first.json() == second.json() and first.json()["status"] == "CANCELLED"
    assert attempts(sale) == ["REVERSED"]
    assert (await sale.client.get(f"tickets/{old}/download", headers=sale.headers[0])).status_code == 409
    stats = (await sale.client.get(f"events/{sale.code}/stats", headers=sale.headers[1])).json()
    assert stats["sold"] == stats["sales_paise"] == stats["fees_paise"] == 0
    sale.hold = (await sale.client.post("reservations", headers={
        **sale.headers[0], "Idempotency-Key": "resale"}, json={
        "event_id": sale.code, "event_seat_ids": sale.ids})).json()
    fresh = (await pay(sale, "resale")).json()["ticket_ids"][0]
    assert (await cancel(sale, code)).json() == first.json()
    assert (await scan(sale, old)).status_code == 409
    assert (await scan(sale, fresh)).json()["status"] == "ADMIT"


async def test_gate_permissions_and_time(sale):
    booking = (await pay(sale)).json()
    ticket = booking["ticket_ids"][0]
    assert (await scan(sale, ticket, 0)).status_code == 403
    gate(sale, owns=False)
    assert (await scan(sale, ticket)).status_code == 404
    assert (await sale.client.get(f"events/{sale.code}/stats", headers=sale.headers[1])).status_code == 404
    gate(sale, hours=3)
    assert (await scan(sale, ticket)).status_code == 409
    gate(sale, hours=0)
    assert (await cancel(sale, booking["booking_id"])).status_code == 409
    assert (await scan(sale, ticket)).status_code == 200


async def test_scan_races_cancellation(sale):
    booking = (await pay(sale)).json()
    gate(sale)
    entry, cancellation = await asyncio.gather(
        scan(sale, booking["ticket_ids"][0]), cancel(sale, booking["booking_id"]))
    assert sorted([entry.status_code, cancellation.status_code]) == [200, 409]
    assert attempts(sale) == (["SUCCESS"] if entry.status_code == 200 else ["REVERSED"])

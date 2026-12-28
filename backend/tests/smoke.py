"""Exercise the web proxy against the same disposable database as the API."""
import json
import sys
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from websockets.sync.client import connect

from app.bookings import credential
from tests.hold_fixture import gate, scenario


def main(origin):
    target = urlparse(origin)
    if target.hostname not in ("web", "127.0.0.1", "localhost") or target.scheme != "http":
        raise ValueError("Use the local test web service")
    with scenario() as demo, httpx.Client(base_url=origin, trust_env=False, timeout=10) as client:
        assert client.get("/api/ready").raise_for_status().json()["database"] == "connected"
        html = client.get("/bookings").raise_for_status().text
        assert 'id="root"' in html
        with connect(f"ws://{target.netloc}/ws/events/{demo.code}", proxy=None, open_timeout=5) as ws:
            def expect(status, version):
                message = json.loads(ws.recv(timeout=5))
                assert message == dict(event="seat_status_updated", event_id=demo.code,
                                       changes=[dict(id=demo.seats[10], status=status, version=version)])

            def purchase(version):
                headers = {**demo.headers[0], "Idempotency-Key": uuid4().hex}
                hold = client.post("/api/reservations", headers=headers, json={
                    "event_id": demo.code, "event_seat_ids": [demo.seats[10]]}).raise_for_status().json()
                expect("RESERVED", version + 1)
                headers["Idempotency-Key"] = uuid4().hex
                booking = client.post("/api/bookings/confirm", headers=headers, json={
                    "reservation_id": hold["id"], "simulation": "SUCCESS"}).raise_for_status().json()
                expect("BOOKED", version + 2)
                return booking["booking_id"], booking["ticket_ids"][0]

            def scan(ticket):
                return client.post("/api/tickets/validate", headers=demo.headers[1], json={
                    "event_id": demo.code, "token": credential(ticket)})

            gate(demo)
            booking, old = purchase(0)
            pdf = client.get(f"/api/tickets/{old}/download", headers=demo.headers[0]).raise_for_status()
            assert pdf.content.startswith(b"%PDF")
            client.post(f"/api/bookings/{booking}/cancel", headers=demo.headers[0]).raise_for_status()
            expect("AVAILABLE", 3)

            _, fresh = purchase(3)
            cancelled = scan(old)
            assert cancelled.status_code == 409 and cancelled.json()["detail"] == "Ticket cancelled."
            entry = scan(fresh).raise_for_status().json()
            assert entry["status"] == "ADMIT" and entry["label"] == "A10"
            duplicate = scan(fresh)
            assert duplicate.status_code == 409 and duplicate.json()["detail"] == "Ticket already used."
            stats = client.get(f"/api/events/{demo.code}/stats", headers=demo.headers[1]).raise_for_status().json()
            assert stats["sold"] == stats["admitted"] == 1
        print("Passed web routing, readiness, hold, checkout, PDF, cancellation, live updates, "
              "resale, cancelled and duplicate rejection, admission and attendance.")


if __name__ == "__main__":
    main(sys.argv[1])

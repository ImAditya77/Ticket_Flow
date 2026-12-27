"""Exercise the web proxy against the same disposable database as the API."""
import json
import sys
from urllib.parse import urlparse

import httpx
from websockets.sync.client import connect

from tests.hold_fixture import scenario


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

            headers = demo.headers[0]
            hold = client.post("/api/reservations", headers=headers, json={
                "event_id": demo.code, "event_seat_ids": [demo.seats[10]]}).raise_for_status().json()
            expect("RESERVED", 1)
            booking = client.post("/api/bookings/confirm", headers=headers, json={
                "reservation_id": hold["id"], "simulation": "SUCCESS"}).raise_for_status().json()
            expect("BOOKED", 2)
            ticket = booking["ticket_ids"][0]
            pdf = client.get(f"/api/tickets/{ticket}/download", headers=headers).raise_for_status()
            assert pdf.content.startswith(b"%PDF")
            client.post(f"/api/bookings/{booking['booking_id']}/cancel", headers=headers).raise_for_status()
            expect("AVAILABLE", 3)
        print("Passed web routing, readiness, hold, checkout, PDF, cancellation and live updates.")


if __name__ == "__main__":
    main(sys.argv[1])

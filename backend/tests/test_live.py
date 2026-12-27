import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import reservations
from app.database import engine
from app.main import app
from tests.hold_fixture import overdue, scenario

pytestmark = pytest.mark.skipif(not engine.url.database.endswith("_test"), reason="Requires test DB")


def test_group_updates_and_reconnect():
    with scenario() as demo, TestClient(app) as client:
        url = "/ws/events/" + demo.code
        seats = [demo.seats[10], demo.seats[11]]
        path = "/api/reservations"
        payload = dict(event_id=demo.code, event_seat_ids=seats)

        def expected(status, version):
            return dict(event="seat_status_updated", event_id=demo.code, changes=[
                dict(id=i, status=status, version=version) for i in seats])

        with client.websocket_connect(url) as a, client.websocket_connect(url) as b:
            hold = client.post(path, headers=demo.headers[0], json=payload).json()
            assert a.receive_json() == b.receive_json() == expected("RESERVED", 1)
            assert client.post(path, headers=demo.headers[1], json=payload).status_code == 409
            client.post(path, headers=demo.headers[0], json=payload)
            client.delete(path + "/" + hold["id"], headers=demo.headers[0])
            assert a.receive_json() == b.receive_json() == expected("AVAILABLE", 2)

        hold = client.post(path, headers=demo.headers[1], json=payload).json()
        with client.websocket_connect(url) as reconnected:
            rows = client.get("/api/events/" + demo.code + "/seats").json()
            assert [r["version"] for r in rows if r["id"] in seats] == [3, 3]
            overdue(hold["id"])
            reservations.expire_batch()
            assert reconnected.receive_json() == expected("AVAILABLE", 4)


def test_unknown_event_rejected():
    with TestClient(app) as client, pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/events/" + "0" * 32):
            pytest.fail("Unexpected subscription")


def test_delivery_failure_cannot_undo_hold(monkeypatch):
    def fail(*args):
        raise RuntimeError("delivery unavailable")

    monkeypatch.setattr(reservations, "publish", fail)
    with scenario() as demo, TestClient(app) as client:
        response = client.post("/api/reservations", headers=demo.headers[0], json={
            "event_id": demo.code, "event_seat_ids": [demo.seats[10]]})
        assert response.status_code == 201
        rows = client.get("/api/events/" + demo.code + "/seats").json()
        assert next(r for r in rows if r["id"] == demo.seats[10])["status"] == "RESERVED"

"""Run from backend using python -m tests.race on a seeded *_test database."""
import asyncio
import json
import os
import socket
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx
import uvicorn
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import engine
from app.main import app
from app.models import EventSeat, Reservation, ReservationItem
from tests.hold_fixture import scenario

COUNT = 100


async def run_round(port):
    with scenario(COUNT) as sample:
        start = asyncio.Event()
        ready = asyncio.Barrier(COUNT + 1)
        limits = httpx.Limits(max_connections=COUNT, max_keepalive_connections=COUNT)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", limits=limits,
                                     timeout=45, trust_env=False) as client:
            async def request(i):
                await ready.wait()
                await start.wait()
                began = perf_counter()
                try:
                    result = await client.post("/api/reservations", headers=sample.headers[i],
                        json={"event_id": sample.code, "event_seat_ids": [sample.seats[10]]})
                    status = result.status_code
                    detail = result.json().get("detail") if "json" in result.headers.get(
                        "content-type", "") else "NON_JSON"
                    code = detail.get("code") if isinstance(detail, dict) else detail
                except httpx.HTTPError as exc:
                    status, code = None, type(exc).__name__
                return dict(customer=i, start_ms=round((began-origin)*1000, 3),
                            elapsed_ms=round((perf_counter()-began)*1000, 3),
                            status=status, code=code)

            tasks = [asyncio.create_task(request(i)) for i in range(COUNT)]
            await ready.wait()
            origin = perf_counter()
            start.set()
            results = await asyncio.gather(*tasks)
        with Session(engine) as db:
            target = db.get(EventSeat, sample.seats[10])
            hold = db.get(Reservation, target.reservation_id) if target.reservation_id else None
            counts = dict(
                active=db.scalar(select(func.count()).select_from(Reservation).where(
                    Reservation.event_id == sample.event_id, Reservation.status == "ACTIVE")),
                reserved=db.scalar(select(func.count()).select_from(EventSeat).where(
                    EventSeat.event_id == sample.event_id, EventSeat.status == "RESERVED")),
                items=db.scalar(select(func.count()).select_from(ReservationItem).where(
                    ReservationItem.event_id == sample.event_id)),
                owner_matches=bool(hold and results[sample.users.index(hold.customer_id)]["status"] == 201),
            )
        times = sorted(r["elapsed_ms"] for r in results)
        starts = [r["start_ms"] for r in results]
        statuses = Counter(str(r["status"]) for r in results)
        passed = (statuses == {"201": 1, "409": 99}
                  and sum(r["code"] == "SEAT_TAKEN" for r in results) == 99
                  and counts == dict(active=1, reserved=1, items=1, owner_matches=True))
        summary = dict(statuses=statuses, database=counts, passed=passed,
                       spread_ms=round(max(starts)-min(starts), 3), median_ms=median(times),
                       p95_ms=times[94], max_ms=max(times))
        print(summary, flush=True)
        return dict(summary=summary, results=results)


async def main():
    if not engine.url.database.endswith("_test"):
        raise RuntimeError("Use a seeded *_test schema")
    with engine.connect() as db:
        settings = db.execute(text("SELECT VERSION(), @@transaction_isolation, @@max_connections")).one()
    revision = os.getenv("GITHUB_SHA") or subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True).strip()
    report = dict(commit=revision,
                  utc=datetime.now(UTC).isoformat(), mysql=settings[0], isolation=settings[1],
                  max_connections=settings[2], http_pool=COUNT, db_pool=engine.pool.size(),
                  max_overflow=10, workers=1, uvicorn=uvicorn.__version__, rounds=[])
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Server failed to start")
                await asyncio.sleep(.02)
            for _ in range(2):
                report["rounds"].append(await run_round(sock.getsockname()[1]))
        finally:
            server.should_exit = True
            await task
    output = Path(os.getenv("REPORT_DIR", "reports")) / (
        "race-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + ".json")
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(output)
    if not all(r["summary"]["passed"] for r in report["rounds"]):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())

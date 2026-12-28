"""Serve the compiled portfolio UI and API from a single HTTPS origin."""
from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .main import app

public = Path(__file__).resolve().parents[1] / "public"
app.mount("/assets", StaticFiles(directory=public / "assets"), name="assets")


@app.get("/", include_in_schema=False)
@app.get("/account", include_in_schema=False)
@app.get("/bookings", include_in_schema=False)
@app.get("/manage", include_in_schema=False)
@app.get("/status", include_in_schema=False)
@app.get("/events/{code}", include_in_schema=False)
def frontend():
    return FileResponse(public / "index.html", headers={"Cache-Control": "no-cache"})

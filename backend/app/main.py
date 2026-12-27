import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from .database import check_database, engine
from .auth import router
from .events import router as events_router
from .live import router as live_router
from .bookings import router as bookings_router
from .operations import router as operations_router
from .reservations import expiry_worker, router as reservations_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker = asyncio.create_task(expiry_worker())
    try:
        yield
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
        engine.dispose()


app = FastAPI(title="TicketFlow API", version="0.1.0", lifespan=lifespan)
app.include_router(router)
app.include_router(events_router)
app.include_router(live_router)
app.include_router(bookings_router)
app.include_router(operations_router)
app.include_router(reservations_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo credentials or raw input in validation errors.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": error["loc"], "msg": error["msg"]} for error in exc.errors()
    ]})


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/ready")
def readiness():
    try:
        check_database()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ready", "database": "connected"}

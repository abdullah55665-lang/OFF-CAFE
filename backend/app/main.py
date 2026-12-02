"""SALMA API + static PWA."""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .api import admin, auth, money, monitor, pos
from .config import get_settings
from .db import get_engine, session_factory

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("salma")

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


async def _job_loop() -> None:
    from .services.jobs import run_locked

    settings = get_settings()
    while True:
        try:
            await asyncio.to_thread(run_locked, session_factory())
        except Exception:  # pragma: no cover
            log.exception("job loop error")
        await asyncio.sleep(settings.job_interval_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = None
    if get_settings().run_jobs and not get_settings().is_test:
        task = asyncio.create_task(_job_loop())
    yield
    if task:
        task.cancel()


app = FastAPI(title="SALMA", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

for r in (auth.router, admin.router, pos.router, money.router, monitor.router):
    app.include_router(r)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    fields = [".".join(str(p) for p in e.get("loc", [])[1:]) for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": {
        "code": "validation", "ar": "بيانات غير صحيحة: " + ", ".join(fields),
        "en": "Invalid data: " + ", ".join(fields), "errors": [str(e.get("msg")) for e in exc.errors()]}})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if not request.url.path.startswith("/api/docs"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
    return response


@app.get("/api/health")
def health():
    with get_engine().connect() as c:
        c.execute(text("SELECT 1"))
    from .services.events import bus

    return {"ok": True, "subscribers": bus.subscriber_count}


if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "not found"})
        target = (FRONTEND_DIST / path).resolve()
        if path and target.is_file() and FRONTEND_DIST in target.parents:
            return FileResponse(target)
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})

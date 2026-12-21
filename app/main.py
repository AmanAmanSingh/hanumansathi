import logging
from contextlib import asynccontextmanager
from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api import router
from app.config import get_settings
from app.shared.db_connection import DBConnection
import time

settings = get_settings()
logging.basicConfig(
    level=settings.LOG_LEVEL.upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)
logger.setLevel(settings.LOG_LEVEL.upper())
logger.propagate = False
if not logger.handlers:
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logger.addHandler(console_handler)


def run_migrations() -> None:
    """Apply Alembic revisions under a PostgreSQL session advisory lock."""
    from psycopg import connect

    with connect(
        settings.DATABASE_URL, connect_timeout=10, autocommit=True
    ) as lock_conn:
        lock_conn.execute("SELECT pg_advisory_lock(721904266)")
        try:
            alembic_cfg = Config(
                str(Path(__file__).resolve().parent.parent / "alembic.ini")
            )
            command.upgrade(alembic_cfg, "head")
        finally:
            lock_conn.execute("SELECT pg_advisory_unlock(721904266)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s", settings.APP_NAME)
    DBConnection()
    try:
        if settings.auto_migrate:
            run_migrations()
        yield
    except Exception:
        logger.exception("Application startup or request lifecycle failed")
        raise
    finally:
        logger.info("Shutting down %s", settings.APP_NAME)
        DBConnection.close_pool()


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="API for the Hanuman Sathi spiritual guidance app",
    lifespan=lifespan,
)
if settings.cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Client-Version",
            "X-Timezone",
        ],
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    duration_ms = getattr(request.state, "request_duration_ms", 0.0)
    logger.exception(
        "API REQUEST FAILED | %s | %s | Status: 500 | Duration: %.2f ms",
        request.method,
        request.url.path,
        duration_ms,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred",
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.perf_counter()

    try:
        response = await call_next(request)
        duration = (time.perf_counter() - start_time) * 1000
        request.state.request_duration_ms = duration
        log_level = (
            logging.ERROR
            if response.status_code >= 500
            else (logging.WARNING if response.status_code >= 400 else logging.INFO)
        )
        logger.log(
            log_level,
            "API REQUEST | %s | %s | Status: %s | Duration: %.2f ms",
            request.method,
            request.url.path,
            response.status_code,
            duration,
        )

        return response

    except Exception:
        request.state.request_duration_ms = (time.perf_counter() - start_time) * 1000
        raise


app.include_router(router)

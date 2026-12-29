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
from app.shared.request_logging import AccessLogPrivacyFilter, log_requests

settings = get_settings()
log_format = "%(asctime)s %(levelname)s %(name)s %(message)s"
logging.basicConfig(level=settings.LOG_LEVEL.upper(), format=log_format)
logger = logging.getLogger(__name__)
logging.getLogger("uvicorn.access").addFilter(AccessLogPrivacyFilter())
app_logger = logging.getLogger("app")
app_logger.setLevel(settings.LOG_LEVEL.upper())
app_logger.propagate = False
if not app_logger.handlers:
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(log_format))
    app_logger.addHandler(console_handler)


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
            # Uvicorn and the application already have console logging configured.
            alembic_cfg.attributes["configure_logging"] = False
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
app.middleware("http")(log_requests)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    duration_ms = getattr(request.state, "request_duration_ms", 0.0)
    logger.error(
        "API REQUEST FAILED | request_id=%s | %s | %s | Status: 500 | Duration: %.2f ms | error=%s",
        getattr(request.state, "log_request_id", "unavailable"),
        request.method,
        getattr(request.scope.get("route"), "path", "<unmatched>"),
        duration_ms,
        type(exc).__name__,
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


app.include_router(router)

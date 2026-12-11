import os
from pathlib import Path
from dotenv import load_dotenv
_backend_dir = Path(__file__).resolve().parent
_repo_root = _backend_dir.parent
user_env = Path.home() / ".smart_attendance" / ".env"
if user_env.exists():
    load_dotenv(user_env, override=False)
for _env_path in (_backend_dir / ".env", _repo_root / ".env"):
    if _env_path.exists():
        load_dotenv(_env_path, override=False)
load_dotenv(override=False)

from fastapi import FastAPI, Request
from routers import auth, students, attendance, management, portal, setup, timetable, websockets, notifications, calendar
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from limiter import limiter
from database import engine, Base, ensure_sqlite_columns, ensure_perf_indexes


from fastapi.middleware.cors import CORSMiddleware

import asyncio
import json
import logging
import re
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from services.cron_worker import background_cron_loop

# Centralized logging for the whole backend. Level is configurable via
# LOG_LEVEL (default INFO). Production/staging emit structured JSON lines
# (one object per record, with request_id correlation); dev stays human-readable.
_request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9\-_]{1,64}")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id_ctx.get()  # type: ignore[attr-defined]
        return True


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


_env_name = os.getenv("ENVIRONMENT", "production").lower()
_log_handler = logging.StreamHandler(sys.stdout)
_log_handler.addFilter(_RequestIdFilter())
if _env_name in ("production", "staging"):
    _log_handler.setFormatter(_JsonLogFormatter())
else:
    _log_handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | [%(request_id)s] %(message)s"))
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    handlers=[_log_handler],
    force=True,
)

logger = logging.getLogger("smart_attendance.startup")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Register active event loop on ws_manager so sync routes and DB hooks can broadcast immediately
    try:
        from services.websocket_manager import ws_manager
        ws_manager.set_event_loop(asyncio.get_running_loop())
    except Exception:
        pass
    # Startup
    if os.getenv("ENVIRONMENT") != "test":
        if not is_dev:
            # Fail-closed startup guard for production secrets & biometric cryptography
            import security as _sec
            raw_sec = (os.getenv("SECRET_KEY") or "").strip()
            if (
                not raw_sec
                or len(raw_sec) < 32
                or raw_sec.lower() in _sec.INSECURE_SECRETS
            ) and os.getenv("ALLOW_EPHEMERAL_SECRET", "").strip().lower() not in ("true", "1", "yes"):
                raise RuntimeError(
                    "SECRET_KEY must be configured with >= 32 chars of high entropy in production."
                )
            if _sec.get_biometric_cipher() is None:
                raise RuntimeError(
                    "cryptography.fernet is required for biometric encryption in production."
                )
        # Safe model creation after full metadata registration
        try:
            Base.metadata.create_all(bind=engine)
        except Exception as e:
            logger.warning("Startup metadata sync note: %s", e)
        # Automatic database column self-healing migration for SQLite & PostgreSQL
        ensure_sqlite_columns()
        # Hot-path performance indexes (idempotent)
        ensure_perf_indexes()
        # Zero-User Cloud Bootstrap (only populates real core accounts if DB has 0 users)
        try:
            from seed_defaults import bootstrap_cloud_core_accounts
            bootstrap_cloud_core_accounts()
        except Exception as e:
            logger.warning("Core account bootstrap note: %s", e)
        asyncio.create_task(background_cron_loop())
    yield
    # Shutdown: nothing to tear down explicitly; cron task is cancelled with the loop.


_is_dev_env = os.getenv("ENVIRONMENT", "production").lower() in ("development", "dev", "local", "test")
app = FastAPI(
    title="Smart Face-Authentication Attendance API",
    lifespan=lifespan,
    docs_url="/docs" if _is_dev_env else None,
    redoc_url="/redoc" if _is_dev_env else None,
    openapi_url="/openapi.json" if _is_dev_env else None,
)


is_dev = _is_dev_env

# Explicit Whitelist for Multi-Portal Architecture
DEFAULT_ORIGINS = [
    "https://web-frontend-five-gray.vercel.app",
    "https://admin-portal-eta-lilac.vercel.app",
    "https://student-portal-one-ruby.vercel.app",
    "https://hod-portal.vercel.app",
    "https://smart-attendance-api-o49f.onrender.com",
]
if is_dev:
    DEFAULT_ORIGINS.extend([
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        "http://localhost:3003",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
        "http://127.0.0.1:3002",
        "http://127.0.0.1:3003",
    ])

env_origins = os.getenv("ALLOWED_ORIGINS")
if env_origins:
    ALLOWED_ORIGINS = [o.strip() for o in env_origins.split(",") if o.strip()]
    ALLOWED_ORIGINS.extend([o for o in DEFAULT_ORIGINS if o not in ALLOWED_ORIGINS])
else:
    ALLOWED_ORIGINS = DEFAULT_ORIGINS

# Lightweight Prometheus-style metrics (zero dependencies; labels use the
# matched route template so cardinality stays bounded by the route table).
_METRICS_LOCK = threading.Lock()
_METRICS_REQUESTS_TOTAL: dict = {}
_METRICS_DURATION_SECONDS: dict = {}
_METRICS_INFLIGHT = {"n": 0}


def _record_metrics(request: Request, status_code: int, duration_seconds: float) -> None:
    path = request.url.path
    if path in ("/metrics", "/api/metrics"):
        return
    route = request.scope.get("route")
    template = getattr(route, "path", None) or "unmatched"
    key = (request.method, template, f"{status_code // 100}xx")
    with _METRICS_LOCK:
        _METRICS_REQUESTS_TOTAL[key] = _METRICS_REQUESTS_TOTAL.get(key, 0) + 1
        bucket = _METRICS_DURATION_SECONDS.get(template)
        if bucket is None:
            _METRICS_DURATION_SECONDS[template] = [duration_seconds, 1]
        else:
            bucket[0] += duration_seconds
            bucket[1] += 1


@app.get("/metrics")
@app.get("/api/metrics")
def metrics_endpoint():
    from fastapi.responses import PlainTextResponse
    with _METRICS_LOCK:
        requests_snapshot = dict(_METRICS_REQUESTS_TOTAL)
        duration_snapshot = {k: list(v) for k, v in _METRICS_DURATION_SECONDS.items()}
        inflight = _METRICS_INFLIGHT["n"]
    lines = [
        "# HELP http_requests_total Total HTTP requests by method, route template and status class.",
        "# TYPE http_requests_total counter",
    ]
    for (method, template, status_class), count in sorted(requests_snapshot.items()):
        lines.append(f'http_requests_total{{method="{method}",path="{template}",status_class="{status_class}"}} {count}')
    lines.append("# HELP http_request_duration_seconds_total Sum of HTTP request durations in seconds.")
    lines.append("# TYPE http_request_duration_seconds_total counter")
    lines.append("# HELP http_request_duration_seconds_count Completed HTTP requests by route template.")
    lines.append("# TYPE http_request_duration_seconds_count counter")
    for template in sorted(duration_snapshot):
        total_seconds, count = duration_snapshot[template]
        lines.append(f'http_request_duration_seconds_total{{path="{template}"}} {total_seconds:.6f}')
        lines.append(f'http_request_duration_seconds_count{{path="{template}"}} {count}')
    lines.append("# HELP http_requests_inflight Requests currently being processed.")
    lines.append("# TYPE http_requests_inflight gauge")
    lines.append(f"http_requests_inflight {inflight}")
    return PlainTextResponse("\n".join(lines) + "\n")


# Enterprise OWASP Security Headers + request-id correlation middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    raw_request_id = request.headers.get("x-request-id", "")
    request_id = raw_request_id if _REQUEST_ID_RE.fullmatch(raw_request_id or "") else uuid.uuid4().hex
    token = _request_id_ctx.set(request_id)
    started_at = time.perf_counter()
    with _METRICS_LOCK:
        _METRICS_INFLIGHT["n"] += 1
    try:
        response = await call_next(request)
    finally:
        _request_id_ctx.reset(token)
        with _METRICS_LOCK:
            _METRICS_INFLIGHT["n"] = max(0, _METRICS_INFLIGHT["n"] - 1)
    _record_metrics(request, response.status_code, time.perf_counter() - started_at)
    response.headers["x-request-id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "0"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if not is_dev:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if "auth" in request.url.path.split("/"):
        # Token-bearing responses must never sit in a shared/browser cache.
        response.headers["Cache-Control"] = "no-store"
    return response

# Scoped CORS Whitelist: Only explicit origins + this project's own Vercel preview deployments
_PORTAL_PREVIEW_REGEX = r"https:\/\/(student-portal|admin-portal|hod-portal|web-frontend)(-[a-z0-9-]+)?\.vercel\.app"
if os.getenv("ALLOWED_ORIGIN_REGEX"):
    _ORIGIN_REGEX = os.getenv("ALLOWED_ORIGIN_REGEX")
elif is_dev or os.getenv("ALLOW_TUNNEL_ORIGINS", "").strip().lower() in ("true", "1", "yes"):
    _ORIGIN_REGEX = (
        rf"^(https?:\/\/(localhost|127\.0\.0\.1|[a-zA-Z0-9-]+\.local|10\.\d{{1,3}}\.\d{{1,3}}\.\d{{1,3}}|100\.\d{{1,3}}\.\d{{1,3}}\.\d{{1,3}}|192\.168\.\d{{1,3}}\.\d{{1,3}}|172\.(1[6-9]|2\d|3[0-1])\.\d{{1,3}}\.\d{{1,3}})(:\d+)?|{_PORTAL_PREVIEW_REGEX}|https:\/\/([a-zA-Z0-9-]+\.)*ngrok-free\.(dev|app)|https:\/\/([a-zA-Z0-9-]+\.)*ngrok\.(io|app|dev)|https:\/\/([a-zA-Z0-9-]+\.)*trycloudflare\.com)$"
    )
else:
    _ORIGIN_REGEX = rf"^{_PORTAL_PREVIEW_REGEX}$"

cors_kwargs = {
    "allow_origins": ALLOWED_ORIGINS,
    "allow_credentials": True,
    "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    "allow_headers": [
        "Authorization",
        "Content-Type",
        "Accept",
        "X-Requested-With",
        "ngrok-skip-browser-warning",
        "device-token",
    ],
    "expose_headers": ["X-Generated-Password", "X-Request-Id", "X-Next-Cursor"],
    "allow_origin_regex": _ORIGIN_REGEX,
}

app.add_middleware(CORSMiddleware, **cors_kwargs)

# Host-header validation: reject requests for hosts this API is not deployed on.
# Override with TRUSTED_HOSTS="api.example.com,*.example.com" (comma-separated).
from starlette.middleware.trustedhost import TrustedHostMiddleware

_trusted_env = os.getenv("TRUSTED_HOSTS", "")
if _trusted_env:
    TRUSTED_HOSTS = [h.strip() for h in _trusted_env.split(",") if h.strip()]
elif is_dev:
    TRUSTED_HOSTS = ["*"]
else:
    TRUSTED_HOSTS = ["localhost", "127.0.0.1", "testserver", "*.onrender.com"]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=TRUSTED_HOSTS)


app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(auth.router)
app.include_router(auth.router, prefix="/api")
app.include_router(students.router)
app.include_router(students.router, prefix="/api")
app.include_router(attendance.router)
app.include_router(attendance.router, prefix="/api")
app.include_router(management.router)
app.include_router(management.router, prefix="/api")
app.include_router(portal.router)
app.include_router(portal.router, prefix="/api")
app.include_router(setup.router)
app.include_router(setup.router, prefix="/api")
app.include_router(timetable.router)
app.include_router(timetable.router, prefix="/api")
app.include_router(websockets.router)
app.include_router(websockets.router, prefix="/api")
app.include_router(notifications.router)
app.include_router(notifications.router, prefix="/api")
app.include_router(calendar.router)
app.include_router(calendar.router, prefix="/api")


@app.get("/")
@app.get("/health")
@app.get("/api/health")
def read_root():
    try:
        from services.email_service import get_email_provider_status
        email_stat = get_email_provider_status()
        if email_stat.get("brevo_configured"):
            email_label = "Active (Brevo HTTPS)"
        elif email_stat.get("webhook_configured"):
            email_label = "Active (Webhook HTTPS)"
        elif email_stat.get("resend_configured"):
            email_label = "Active (Resend HTTPS)"
        elif email_stat.get("smtp_configured"):
            email_label = "Active (SMTP)"
        else:
            email_label = "Not Configured"
    except Exception:
        resend_key = os.getenv("RESEND_API_KEY", "")
        has_smtp = bool(os.getenv("SMTP_USER") and os.getenv("SMTP_PASSWORD"))
        has_resend = bool(resend_key and resend_key != "re_mock_key_for_dev")
        email_label = "Active" if (has_smtp or has_resend) else "Not Configured"
    return {
        "message": "Smart Face-Authentication Attendance API Online",
        "status": "healthy",
        "service": "Smart Attendance API",
        "version": "1.0.0",
        "email_service": email_label
    }


@app.get("/ready")
@app.get("/api/ready")
def readiness_check():
    """Readiness (distinct from liveness above): DB reachable via a cheap SELECT 1.

    /health intentionally does NOT touch the database, so a DB blip cannot
    restart-loop healthy app processes; /ready is what load balancers should
    gate traffic on.
    """
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content={"status": "not_ready", "database": False})
    return {"status": "ready", "database": True}

if __name__ == "__main__":
    import uvicorn
    import os
    is_dev = os.getenv("ENVIRONMENT", "production").lower() in ("development", "dev", "local")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=is_dev)

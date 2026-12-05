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
import models
from database import engine, Base, ensure_sqlite_columns, ensure_perf_indexes, is_sqlite


from fastapi.middleware.cors import CORSMiddleware

import asyncio
import logging
from contextlib import asynccontextmanager
from services.cron_worker import background_cron_loop

# Centralized structured logging for the whole backend. Level is configurable via
# LOG_LEVEL (default INFO); set to DEBUG for verbose diagnostics in development.
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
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


app = FastAPI(title="Smart Face-Authentication Attendance API", lifespan=lifespan)


is_dev = os.getenv("ENVIRONMENT", "production").lower() in ("development", "dev", "local")

# Explicit Whitelist for Multi-Portal Architecture + Private LAN regex + Vercel + Ngrok
DEFAULT_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:3002",
    "http://localhost:3003",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
    "http://127.0.0.1:3002",
    "http://127.0.0.1:3003",
    "https://web-frontend-five-gray.vercel.app",
    "https://admin-portal-eta-lilac.vercel.app",
    "https://student-portal-one-ruby.vercel.app",
    "https://hod-portal.vercel.app",
    "https://smart-attendance-api-o49f.onrender.com",
]

env_origins = os.getenv("ALLOWED_ORIGINS")
if env_origins:
    ALLOWED_ORIGINS = [o.strip() for o in env_origins.split(",") if o.strip()]
    ALLOWED_ORIGINS.extend([o for o in DEFAULT_ORIGINS if o not in ALLOWED_ORIGINS])
else:
    ALLOWED_ORIGINS = DEFAULT_ORIGINS

from fastapi.responses import Response

# Universal Preflight Handler to ensure cloud tunnels and Vercel cross-origin never fail
@app.options("/{rest_of_path:path}")
async def preflight_handler(rest_of_path: str, request: Request):
    origin = request.headers.get("origin", "*")
    headers = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS, PATCH",
        "Access-Control-Allow-Headers": request.headers.get(
            "Access-Control-Request-Headers",
            "Content-Type, Authorization, ngrok-skip-browser-warning, Accept, X-Requested-With, device-token"
        ),
    }
    return Response(status_code=200, headers=headers)

# Enterprise OWASP Security Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

# Explicit Whitelist for Multi-Portal Architecture (Outermost Middleware)
cors_kwargs = {
    "allow_origins": ALLOWED_ORIGINS,
    "allow_credentials": True,
    "allow_methods": ["*"],
    "allow_headers": ["*"],
    "expose_headers": ["X-Generated-Password"],
    "allow_origin_regex": r"^(https?:\/\/(localhost|127\.0\.0\.1|[a-zA-Z0-9-]+\.local|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|100\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})(:\d+)?|https:\/\/([a-zA-Z0-9-]+\.)*vercel\.app|https:\/\/([a-zA-Z0-9-]+\.)*ngrok-free\.(dev|app)|https:\/\/([a-zA-Z0-9-]+\.)*ngrok\.(io|app|dev)|https:\/\/([a-zA-Z0-9-]+\.)*trycloudflare\.com)$",
}

app.add_middleware(CORSMiddleware, **cors_kwargs)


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

if __name__ == "__main__":
    import uvicorn
    import os
    is_dev = os.getenv("ENVIRONMENT", "production").lower() in ("development", "dev", "local")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=is_dev)

import os
from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address


def get_client_ip(request: Request) -> str:
    """Resolve real client IP behind Render/Vercel reverse proxies."""
    forwarded = request.headers.get("x-forwarded-for") or request.headers.get("X-Forwarded-For")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    real_ip = request.headers.get("x-real-ip") or request.headers.get("X-Real-IP")
    if real_ip and real_ip.strip():
        return real_ip.strip()
    return get_remote_address(request)


# Centralized rate limiter shared across all routers and main application.
# Disabled automatically under the automated test environment so the suite is
# deterministic and never flakes on 429s; fully active in dev/prod.
_limiter_enabled = os.getenv("ENVIRONMENT", "production").lower() not in ("test",)

limiter = Limiter(key_func=get_client_ip, enabled=_limiter_enabled)
import logging
import os
from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

logger = logging.getLogger(__name__)


def get_client_ip(request: Request) -> str:
    """
    Resolve real client IP behind trusted Render/Vercel reverse proxies.
    Uses the rightmost forwarded hop (appended by the edge proxy) rather than
    the spoofable leftmost client header.
    """
    trust_proxy = os.getenv("TRUST_PROXY_HEADERS", "true").strip().lower() in ("true", "1", "yes")
    if trust_proxy:
        real_ip = request.headers.get("x-real-ip") or request.headers.get("X-Real-IP")
        if real_ip and real_ip.strip():
            return real_ip.strip()
        forwarded = request.headers.get("x-forwarded-for") or request.headers.get("X-Forwarded-For")
        if forwarded:
            hops = [ip.strip() for ip in forwarded.split(",") if ip.strip()]
            if hops:
                return hops[-1]
    return get_remote_address(request)


# Centralized rate limiter shared across all routers and main application.
# Disabled automatically under the automated test environment so the suite is
# deterministic and never flakes on 429s; fully active in dev/prod.
_limiter_enabled = os.getenv("ENVIRONMENT", "production").lower() not in ("test",)
_storage_uri = (os.getenv("RATELIMIT_STORAGE_URI") or os.getenv("REDIS_URL") or "").strip() or "memory://"

try:
    limiter = Limiter(key_func=get_client_ip, enabled=_limiter_enabled, storage_uri=_storage_uri)
except Exception:
    # Misconfigured/unavailable external storage (e.g. Redis down at boot)
    # must never take the API down; fall back to per-process memory limits.
    logger.warning("Rate-limit storage %r unavailable; falling back to memory://", _storage_uri)
    limiter = Limiter(key_func=get_client_ip, enabled=_limiter_enabled, storage_uri="memory://")

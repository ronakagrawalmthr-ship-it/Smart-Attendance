"""Live internet calendar feed (real data, no mocks).

Primary source: Wikipedia's public "On this day" API
(https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/{holidays|events}/{mm}/{dd})
which returns REAL holidays/observances and notable events for any calendar date,
key-free and reliable, covering India and the world.

If the network is unavailable (or in the test environment) the caller falls back
to real bundled/DB data — never fabricated events. Every item carries a `source`
so the UI can be truthful about where it came from.
"""

import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

_USER_AGENT = "SmartAttendance/1.0 (campus calendar)"
_CACHE_TTL_SECONDS = 6 * 3600  # 6 hours
_ERROR_CACHE_TTL_SECONDS = 60  # retry transient failures after 1 minute
_CACHE: Dict[str, Tuple[float, Optional[List[str]]]] = {}


def _is_test_env() -> bool:
    return os.getenv("ENVIRONMENT", "production").lower() in ("test", "testing")


def _http_get_json(url: str, timeout: int = 8) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _onthisday(kind: str, mm: int, dd: int) -> Optional[List[str]]:
    """Return real 'on this day' texts for a date, or None on failure."""
    key = f"{kind}-{mm:02d}-{dd:02d}"
    now = time.time()
    cached = _CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]

    if _is_test_env():
        return None  # keep tests deterministic / offline

    url = f"https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/{kind}/{mm:02d}/{dd:02d}"
    try:
        data = _http_get_json(url)
        raw = data.get(kind, []) or []
        texts = [str(i.get("text", "")).strip() for i in raw if i.get("text")]
        result: Optional[List[str]] = texts
    except Exception:
        result = None

    ttl = _CACHE_TTL_SECONDS if result is not None else _ERROR_CACHE_TTL_SECONDS
    _CACHE[key] = (now + ttl, result)
    return result


def _clean_holidays(texts: Optional[List[str]]) -> List[Dict[str, str]]:
    """Filter out noisy feast-day entries, keep real observances/festivals."""
    if not texts:
        return []
    out: List[Dict[str, str]] = []
    seen = set()
    for t in texts:
        low = t.lower()
        if "feast day" in low or low.startswith("observance:"):
            continue
        name = t.split("\n")[0].strip()
        if not name or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "category": "Observance", "blurb": t.replace("\n", " — ")})
    return out


def fetch_live_today(reference: date) -> Dict[str, Any]:
    """Real internet data for the given date: holidays/observances + notable events."""
    holidays = _clean_holidays(_onthisday("holidays", reference.month, reference.day))
    raw_events = _onthisday("events", reference.month, reference.day) or []
    events: List[str] = [e.replace("\n", " ").strip() for e in raw_events if e][:3]
    live_ok = bool(holidays) or bool(events)
    return {
        "source": "live:wikimedia" if live_ok else "offline",
        "holidays": holidays,
        "events": events,
    }


def fetch_live_range(start: date, end: date, max_workers: int = 8) -> Dict[str, List[Dict[str, str]]]:
    """Real holidays/observances for every date in [start, end], fetched in parallel.

    Returns { 'YYYY-MM-DD': [ {name, category, blurb}, ... ] }. Empty in the test
    environment (deterministic / offline). Per-day results are cached.
    """
    if end < start:
        return {}
    if _is_test_env():
        return {}

    days: List[date] = []
    d = start
    while d <= end:
        days.append(d)
        d += timedelta(days=1)

    def _one(dd: date) -> Tuple[str, List[Dict[str, str]]]:
        return dd.strftime("%Y-%m-%d"), _clean_holidays(_onthisday("holidays", dd.month, dd.day))

    result: Dict[str, List[Dict[str, str]]] = {}
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for dstr, holds in ex.map(_one, days):
                result[dstr] = holds
    except Exception:
        for dd in days:
            result[dd.strftime("%Y-%m-%d")] = _clean_holidays(_onthisday("holidays", dd.month, dd.day))
    return result
"""Real, LIVE special-day / festival engine for the Dynamic Island.

ZERO-FIXED / ZERO-MOCK GUARANTEE:
- Festivals and observances are fetched LIVE from the internet (Wikipedia
  "On This Day" via live_calendar). There is NO hardcoded/fixed festival table.
- College-specific holidays/exam breaks are pulled live from the database.
- If the network is unavailable (or in the test environment) the feed is empty
  rather than showing invented/fixed events. A `source` field is always returned
  so the UI stays truthful about where the data came from.

Dates are computed in Indian Standard Time (IST, UTC+05:30) via today_ist_date().
"""

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

try:
    from ..time_utils import today_ist_date
except (ImportError, ValueError):
    try:
        from time_utils import today_ist_date
    except (ImportError, ValueError):
        from datetime import timezone
        def today_ist_date() -> date:
            return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()

try:
    from .live_calendar import fetch_live_today, fetch_live_range
except (ImportError, ValueError):
    from live_calendar import fetch_live_today, fetch_live_range  # type: ignore


def _institutional_holidays(db, reference: date) -> List[Dict[str, str]]:
    """Pull real college-declared holidays / exam breaks from the database."""
    if db is None:
        return []
    try:
        import models  # local import to avoid circulars
    except Exception:
        try:
            from .. import models  # type: ignore
        except Exception:
            return []

    from sqlalchemy import or_, and_

    today_str = reference.strftime("%Y-%m-%d")
    horizon = (reference + timedelta(days=30)).strftime("%Y-%m-%d")
    try:
        rows = (
            db.query(models.Holiday)
            .filter(
                or_(
                    and_(models.Holiday.date >= today_str, models.Holiday.date <= horizon),
                    and_(
                        models.Holiday.end_date.isnot(None),
                        models.Holiday.end_date >= today_str,
                        models.Holiday.date <= horizon,
                    ),
                )
            )
            .order_by(models.Holiday.date.asc())
            .limit(3)
            .all()
        )
    except Exception:
        return []

    out: List[Dict[str, str]] = []
    for h in rows:
        out.append({
            "title": h.title,
            "date": h.date,
            "event_type": getattr(h, "event_type", "HOLIDAY") or "HOLIDAY",
        })
    return out


def observances_in_range(start: date, end: date) -> List[Dict[str, Any]]:
    """LIVE observances/festivals between start and end (inclusive), oldest first."""
    rng = fetch_live_range(start, end)
    out: List[Dict[str, Any]] = []
    for dstr in sorted(rng.keys()):
        for h in rng[dstr]:
            out.append({"date": dstr, "name": h["name"], "category": h["category"], "blurb": h["blurb"]})
    return out


def _next_live_upcoming(reference: date, within_days: int = 21) -> Optional[Dict[str, Any]]:
    """Next real observance on/after reference, scanning live (parallel, cached)."""
    rng = fetch_live_range(reference, reference + timedelta(days=within_days))
    for offset in range(0, within_days + 1):
        day = reference + timedelta(days=offset)
        holds = rng.get(day.strftime("%Y-%m-%d"), [])
        if holds:
            first = holds[0]
            return {
                "date": day.strftime("%Y-%m-%d"),
                "days_away": offset,
                "name": first["name"],
                "category": first["category"],
                "blurb": first["blurb"],
            }
    return None


def get_special_day_context(db=None, reference_date: Optional[date] = None) -> Dict[str, Any]:
    """Build the LIVE special-day payload consumed by the Dynamic Island.

    Prefers live internet data. Never fabricates events: if offline, today's list
    is empty and the headline falls back to real DB holidays or a neutral message.
    """
    ref = reference_date or today_ist_date()

    live = fetch_live_today(ref)
    is_live = live.get("source") == "live:wikimedia"
    today_obs: List[Dict[str, str]] = live.get("holidays", []) if is_live else []
    events_today: List[str] = live.get("events", []) if is_live else []

    upcoming = None
    institutional = _institutional_holidays(db, ref)
    if not today_obs and not events_today and not institutional:
        # Only scan ahead (heavier, parallel) when today has nothing real to show.
        upcoming = _next_live_upcoming(ref)

    headline = ""
    tag = ""
    if today_obs:
        headline = f"Today is {today_obs[0]['name']}"
        tag = today_obs[0]["category"].upper()
    elif events_today:
        headline = f"On this day: {events_today[0]}"
        tag = "ON THIS DAY"
    elif institutional:
        headline = f"{institutional[0]['title']} on {institutional[0]['date']}"
        tag = "CAMPUS"
    elif upcoming:
        if upcoming["days_away"] == 0:
            headline = f"Today is {upcoming['name']}"
        elif upcoming["days_away"] <= 30:
            headline = f"{upcoming['name']} in {upcoming['days_away']} day(s)"
        else:
            headline = f"Next up: {upcoming['name']}"
        tag = upcoming["category"].upper()
    else:
        headline = f"{ref.strftime('%A, %d %b %Y')}"
        tag = "TODAY"

    return {
        "date": ref.strftime("%Y-%m-%d"),
        "weekday": ref.strftime("%A"),
        "today": today_obs,
        "events_today": events_today,
        "upcoming": upcoming,
        "institutional": institutional,
        "headline": headline,
        "tag": tag,
        "source": live.get("source", "offline"),
    }
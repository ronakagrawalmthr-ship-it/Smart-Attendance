"""Public calendar endpoints powering the Dynamic Island's LIVE special-day feed.

No authentication required: these expose only non-sensitive, real observance data
fetched live from the internet (plus the college's own declared holidays).
"""

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

try:
    from .. import database
    from ..services.special_days import get_special_day_context, observances_in_range
    from ..time_utils import today_ist_date
except (ImportError, ValueError):
    import database
    from services.special_days import get_special_day_context, observances_in_range
    try:
        from time_utils import today_ist_date
    except (ImportError, ValueError):
        from datetime import datetime, timezone
        def today_ist_date():
            return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()

router = APIRouter(
    prefix="/calendar",
    tags=["Calendar"],
)


@router.get("/special-day")
def read_special_day(db: Session = Depends(database.get_db)):
    """Today's LIVE observances + the next upcoming one, for the Dynamic Island."""
    return get_special_day_context(db=db)


@router.get("/festivals")
def list_festivals(days: int = Query(default=30, ge=1, le=60, description="Look-ahead window in days (live)")):
    """LIVE festival/observance list for the next `days` days (fetched from the internet)."""
    start = today_ist_date()
    end = start + timedelta(days=days)
    items = observances_in_range(start, end)
    return {
        "from": start.strftime("%Y-%m-%d"),
        "to": end.strftime("%Y-%m-%d"),
        "count": len(items),
        "source": "live:wikimedia" if items else "offline",
        "festivals": items,
    }
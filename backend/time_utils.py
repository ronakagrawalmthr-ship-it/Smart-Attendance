from datetime import datetime, timezone, timedelta
from typing import Optional

import os

# Indian Standard Time (UTC + 05:30) - College and Institutional Standard Timezone
# Configurable via TIMEZONE_OFFSET_HOURS (default 5.5) for multi-region deployments
try:
    _offset_hours = float(os.getenv("TIMEZONE_OFFSET_HOURS", 5.5))
    _total_offset_minutes = int(round(_offset_hours * 60))
    IST = timezone(timedelta(minutes=_total_offset_minutes))
except Exception:
    IST = timezone(timedelta(hours=5, minutes=30))

def to_ist(dt: Optional[datetime]) -> datetime:
    """Normalizes timezone-aware datetimes to IST; preserves naive IST datetimes."""
    if dt is None:
        return now_ist_naive()
    if dt.tzinfo is not None:
        return dt.astimezone(IST).replace(tzinfo=None)
    return dt

def now_ist() -> datetime:
    """Returns current datetime in Indian Standard Time (timezone-aware)"""
    return datetime.now(IST)

def now_ist_naive() -> datetime:
    """Returns current datetime in Indian Standard Time as naive datetime for DB storage"""
    return datetime.now(IST).replace(tzinfo=None)

def today_ist_str() -> str:
    """Returns today's date string 'YYYY-MM-DD' in Indian Standard Time"""
    return datetime.now(IST).strftime("%Y-%m-%d")

def today_ist_date():
    """Returns today's date object in Indian Standard Time"""
    return datetime.now(IST).date()

def today_ist_day_name() -> str:
    """Returns today's day of week name (e.g. 'Monday', 'Wednesday') in IST"""
    return datetime.now(IST).strftime("%A")

def today_ist_formatted() -> str:
    """Returns human-friendly date string (e.g. 'Saturday, 21 November 2026') in IST"""
    return datetime.now(IST).strftime("%A, %d %B %Y")

def format_time_ist(dt: Optional[datetime] = None, fmt: str = "%I:%M %p") -> str:
    """Formats a datetime in Indian Standard Time (12-hour AM/PM)"""
    if dt is None:
        return datetime.now(IST).strftime(fmt)
    dt_ist = to_ist(dt)
    return dt_ist.strftime(fmt)

def format_datetime_ist(dt: Optional[datetime] = None, fmt: str = "%Y-%m-%d %I:%M:%S %p") -> str:
    """Formats a datetime with full date and 12-hour AM/PM in IST"""
    if dt is None:
        return datetime.now(IST).strftime(fmt)
    dt_ist = to_ist(dt)
    return dt_ist.strftime(fmt)



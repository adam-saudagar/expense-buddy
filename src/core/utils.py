import logging
import re
from datetime import datetime, timedelta
from typing import Optional

import zoneinfo
from zoneinfo import ZoneInfo

from src.core import config

logger = logging.getLogger("expense-buddy.utils")

def resolve_timezone(input_str: str) -> Optional[str]:
    """
    Resolves human input, abbreviations, or IANA strings into a valid canonical IANA timezone.
    Returns None if the timezone cannot be resolved.
    """
    raw = input_str.strip()
    if not raw:
        return None

    # 1. Direct ZoneInfo lookup
    try:
        zi = ZoneInfo(raw)
        return zi.key
    except Exception:
        pass

    # 2. Common abbreviations
    abbrs = {
        "ist": "Asia/Kolkata",
        "cet": "Europe/Berlin",
        "cest": "Europe/Berlin",
        "gmt": "UTC",
        "utc": "UTC",
        "est": "America/New_York",
        "edt": "America/New_York",
        "cst": "America/Chicago",
        "pst": "America/Los_Angeles",
        "pdt": "America/Los_Angeles",
        "bst": "Europe/London",
        "jst": "Asia/Tokyo",
        "aest": "Australia/Sydney",
    }
    if raw.lower() in abbrs:
        return abbrs[raw.lower()]

    # 3. Case-insensitive match against all available timezones
    all_tzs = zoneinfo.available_timezones()
    lower_map = {tz.lower(): tz for tz in all_tzs}
    if raw.lower() in lower_map:
        return lower_map[raw.lower()]

    # 4. Suffix match (e.g. 'Berlin' -> 'Europe/Berlin')
    cleaned_suffix = raw.lower().replace(" ", "_")
    matches = [tz for tz in all_tzs if tz.lower().endswith(f"/{cleaned_suffix}")]
    if len(matches) == 1:
        return matches[0]

    return None


def get_timezone() -> ZoneInfo:
    """
    Returns the configured ZoneInfo instance, falling back to UTC if invalid.
    """
    tz_name = config.get_timezone_name()
    try:
        return ZoneInfo(tz_name)
    except Exception:
        # Falling back keeps the bot running, so the bad name has to be audible.
        logger.warning("Unknown timezone %r — using UTC. Fix with /setting timezone.", tz_name)
        return ZoneInfo("UTC")


def get_current_datetime() -> datetime:
    """
    Returns the current datetime in the configured timezone.
    """
    return datetime.now(get_timezone())


def get_current_date() -> str:
    """
    Returns today's date formatted as YYYY-MM-DD in the configured timezone.
    """
    return get_current_datetime().strftime("%Y-%m-%d")


def parse_date_input(val: str) -> Optional[str]:
    """
    Parses human-friendly date strings into YYYY-MM-DD using the configured timezone.
    Input: the raw argument a user typed; output: the date as YYYY-MM-DD, or None when
    the string is not one of the accepted forms.
    Supports:
      - 'today', 'yesterday'
      - '1d', '2d', '3d ago'
      - 'YYYY-MM-DD', 'DD/MM/YYYY', 'DD.MM.YYYY', 'DD-MM-YYYY', 'YYYY/MM/DD'
      - a bare day number '1'..'31' — the most recent date with that day of the month,
        so '29' typed on 2026-12-06 means 2026-11-29
    """
    if not val:
        return None
    cleaned = val.strip().lower()
    now = get_current_datetime()

    if cleaned in ("today",):
        return now.strftime("%Y-%m-%d")
    if cleaned in ("yesterday",):
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")

    match_rel = re.match(r"^-?(\d+)d(?:ays)?(?:_?ago)?$", cleaned)
    if match_rel:
        days = int(match_rel.group(1))
        return (now - timedelta(days=days)).strftime("%Y-%m-%d")

    # A bare day number means the last time that day of the month happened. Months too
    # short to hold the day are skipped ('31' skips November), and a day equal to today's
    # stays in this month. 24 tries is more than any day-of-month can need.
    match_day = re.match(r"^(\d{1,2})$", cleaned)
    if match_day:
        day = int(match_day.group(1))
        if not 1 <= day <= 31:
            return None
        year, month = now.year, now.month
        for _ in range(24):
            try:
                candidate = datetime(year, month, day)
            except ValueError:
                candidate = None
            if candidate and candidate.date() <= now.date():
                return candidate.strftime("%Y-%m-%d")
            month -= 1
            if month == 0:
                month, year = 12, year - 1
        return None

    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def eval_amount_expression(raw: str) -> float:
    """
    Safely evaluate a simple arithmetic expression from user input.
    Supports: numbers, +, -, *, /, //, %, parentheses, unary minus/plus.
    Uses the `simpleeval` library which walks an AST internally — no eval()/exec().

    Input: a raw string like "10+20", "(50+30)*2", "100/3", or "12.50"
    Returns: the evaluated float
    Raises: ValueError if the expression is invalid or contains unsupported syntax
    """
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Amount expression is empty")
    try:
        from simpleeval import simple_eval
        result = simple_eval(cleaned)
        return float(result)
    except (ImportError, Exception) as exc:
        raise ValueError(f"Invalid amount expression: {raw}") from exc

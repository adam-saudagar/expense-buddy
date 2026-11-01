import re
from datetime import datetime, timedelta
from typing import Optional, Tuple

# Excel serial epoch (days since Dec 30, 1899)
EXCEL_EPOCH = datetime(1899, 12, 30)


def clean_onedrive_path(raw_path: str) -> str:
    """
    Cleans raw OneDrive or SharePoint file paths/URLs to a clean relative path.
    """
    path = raw_path.strip()
    if not path:
        return ""
    path = re.split(r"[?&]", path)[0]
    if "onedrive.live.com" in path or "sharepoint.com" in path or path.startswith("http"):
        match = re.search(r"/personal/[^/]+/(.+)$", path)
        if match:
            path = match.group(1)
        else:
            match_doc = re.search(r"(Documents/.+)$", path, re.IGNORECASE)
            if match_doc:
                path = match_doc.group(1)
    return path.strip("/")


def parse_date_input(val: str) -> Optional[str]:
    """
    Parses human-friendly date strings into YYYY-MM-DD.
    Supports:
      - 'today', 'yesterday'
      - '1d', '2d', '3d ago'
      - 'YYYY-MM-DD', 'DD/MM/YYYY', 'DD.MM.YYYY', 'DD-MM-YYYY', 'YYYY/MM/DD'
    """
    if not val:
        return None
    cleaned = val.strip().lower()
    now = datetime.now()

    if cleaned in ("today",):
        return now.strftime("%Y-%m-%d")
    if cleaned in ("yesterday",):
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")

    match_rel = re.match(r"^-?(\d+)d(?:ays)?(?:_?ago)?$", cleaned)
    if match_rel:
        days = int(match_rel.group(1))
        return (now - timedelta(days=days)).strftime("%Y-%m-%d")

    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def parse_serial_date(date_str: str) -> Tuple[int, datetime]:
    """
    Parses a date string into an Excel serial integer and a datetime object.
    """
    parsed = parse_date_input(date_str)
    if parsed:
        dt = datetime.strptime(parsed, "%Y-%m-%d")
    else:
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            dt = datetime.now()
    serial_date = (dt - EXCEL_EPOCH).days
    return serial_date, dt


def excel_serial_to_date(serial: int | float) -> str:
    """
    Converts an Excel serial day number to YYYY-MM-DD string.
    """
    return (EXCEL_EPOCH + timedelta(days=serial)).strftime("%Y-%m-%d")

"""Ask GitHub once a day whether a newer version is out. Nothing is downloaded or installed, and nothing about the person is sent."""

import re

import httpx

from . import __version__, db

LATEST = "https://api.github.com/repos/mithilyr/job-desk/releases/latest"


def number(v) -> tuple:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(map(int, m.groups())) if m else ()


def look():
    """Remember the newest version number. Silent when offline: it tries again the next day."""
    if not db.settings()["check_updates"] or (db.get("latest") or {}).get("day") == db.today():
        return
    version = (db.get("latest") or {}).get("version", "")
    try:
        r = httpx.get(LATEST, headers={"User-Agent": "job-desk"}, timeout=15, follow_redirects=True)
        tag = r.json().get("tag_name", "") if r.status_code == 200 else ""
        version = tag.lstrip("v") if number(tag) else version
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    db.put("latest", {"day": db.today(), "version": version})


def newer() -> str:
    """The newer version's number, or empty."""
    v = (db.get("latest") or {}).get("version", "")
    return v if db.settings()["check_updates"] and number(v) > number(__version__) else ""

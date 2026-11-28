"""Which photos count: the active window and camera list from config/settings.json.

The cameras were moved around before this season, so older photos are noise.
Only photos on or after ``start_date`` from cameras not in ``exclude_cameras``
are used anywhere (sync, detection, classification, dashboard).
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / "config" / "settings.json"


def settings() -> dict:
    return json.loads(SETTINGS.read_text())


def start_dt() -> datetime:
    return datetime.fromisoformat(settings()["start_date"])


def excluded() -> set[str]:
    return set(settings().get("exclude_cameras", {}))


def photo_dt(p: dict) -> datetime | None:
    try:
        t = datetime.strptime(p["local"], "%m%d%Y%H%M%S")
    except Exception:
        return None
    return t if t.year >= 2000 else None


def in_window(p: dict, start: datetime | None = None, ex: set[str] | None = None) -> bool:
    start = start or start_dt()
    ex = excluded() if ex is None else ex
    t = photo_dt(p)
    return t is not None and t >= start and p["camera_id"] not in ex


def active_photos(path: Path | None = None) -> dict[str, dict]:
    """photoId -> photo row (+ local_dt) for every photo inside the window."""
    path = path or ROOT / "data" / "photos.jsonl"
    start, ex = start_dt(), excluded()
    out = {}
    for line in path.read_text().splitlines():
        p = json.loads(line)
        if in_window(p, start, ex):
            p["local_dt"] = photo_dt(p)
            out[p["id"]] = p
    return out

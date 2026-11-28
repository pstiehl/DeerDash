"""Pull photo metadata + images from every camera on the Reveal account.

    REVEAL_EMAIL=... REVEAL_PASSWORD=... python scripts/sync_reveal.py [--max-new N]

Writes
  data/photos.jsonl   one row per photo (public-safe: no GPS, no signed URLs)
  data/cameras.json   camera list (name, model, battery, signal, last seen)
  data/raw/<photoId>  full-size image (git-ignored)
Incremental: stops paging a camera when it reaches photos it already has, or
photos older than config/settings.json start_date. Cameras listed in
exclude_cameras (e.g. the Little Rock house) are skipped entirely.
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from deerdash.reveal import Reveal  # noqa: E402
from deerdash.window import excluded, in_window, photo_dt, start_dt  # noqa: E402

DATA = ROOT / "data"
RAW = DATA / "raw"
INDEX = DATA / "photos.jsonl"


def _lit(v):
    if isinstance(v, str) and v[:1] in "{[":
        try:
            return ast.literal_eval(v)
        except Exception:
            return None
    return v


def clean(ph: dict) -> dict:
    w = _lit(ph.get("weatherRecord")) or {}
    return {
        "id": ph["photoId"],
        "camera_id": ph["cameraId"],
        "camera": ph.get("cameraName") or ph.get("cameraLocation"),
        "utc": ph.get("photoDateUtc"),
        "local": ph.get("photoTimestamp"),  # MMDDYYYYHHMMSS camera-local
        "type": ph.get("photoType"),
        "temp_f": w.get("temperature"),
        "pressure": w.get("barometricPressure"),
        "wind_mph": w.get("windSpeed"),
        "wind_dir": w.get("windDirectionCardinal") or w.get("windDirection"),
        "moon": w.get("moonPhase") or w.get("moonPhaseName"),
        "sun": w.get("sunPhase"),
        "sky": w.get("wxPhraseLong") or w.get("conditions"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-new", type=int, default=0, help="cap downloads (0 = all)")
    ap.add_argument("--no-images", action="store_true")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    known = {}
    if INDEX.exists():
        for line in INDEX.read_text().splitlines():
            r = json.loads(line)
            if in_window(r):  # drop photos from before the window / excluded cameras
                known[r["id"]] = r
    rv = Reveal()
    cams = rv.cameras()
    (DATA / "cameras.json").write_text(json.dumps([{
        "id": c["cameraId"], "name": c.get("name"), "model": c.get("model"),
        "battery": (c.get("status") or {}).get("batteryLevel"),
        "signal": (c.get("status") or {}).get("signal"),
        "temp_c": (c.get("status") or {}).get("temperature"),
        "last_seen_ms": (c.get("status") or {}).get("lastTransmissionTimestamp"),
    } for c in cams], indent=1))

    new, urls = [], {}
    seen_ids = set(known)
    # all-cameras feed first (covers cameras re-registered under new ids),
    # then each current camera to get past the 10k window of the combined feed
    start, ex = start_dt(), excluded()
    for cid in [None] + [c["cameraId"] for c in cams if c["cameraId"] not in ex]:
        for ph in rv.photos(cid, stop_at=set(known)):
            row = clean(ph)
            t = photo_dt(row)
            if t is not None and t < start:
                break  # newest-first: everything after this is older
            if ph["photoId"] in seen_ids or row["camera_id"] in ex:
                continue
            seen_ids.add(ph["photoId"])
            new.append(row)
            urls[ph["photoId"]] = ph.get("photoUrl")
        print(f"camera {cid or 'ALL'}: {len(new)} new so far", flush=True)

    with INDEX.open("w") as f:
        for r in list(known.values()) + new:
            f.write(json.dumps(r) + "\n")
    print(f"index: {len(known) + len(new)} photos ({len(new)} new)", flush=True)

    if a.no_images:
        return
    todo = [(pid, u) for pid, u in urls.items() if u and not (RAW / pid).exists()]
    if a.max_new:
        todo = todo[: a.max_new]
    s = requests.Session()

    def dl(item):
        pid, u = item
        try:
            r = s.get(u, timeout=60)
            r.raise_for_status()
            (RAW / pid).write_bytes(r.content)
            return 1
        except Exception:
            return 0

    with ThreadPoolExecutor(16) as ex:
        ok = sum(ex.map(dl, todo))
    print(f"images: downloaded {ok}/{len(todo)}", flush=True)


if __name__ == "__main__":
    main()

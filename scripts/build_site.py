"""Build the static Deer Camp dashboard into site/.

    python scripts/build_site.py

Reads   data/photos.jsonl, data/detections.jsonl, data/deer_class.jsonl, data/cameras.json,
        config/settings.json (active window + excluded cameras),
        config/deer.json (named deer + box -> deer assignments)
Writes  site/data.json, site/media/<photo>.jpg (deer photos only, resized, metadata stripped).
site/index.html is hand-written; site/ is what GitHub Pages serves.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from deerdash.window import active_photos, excluded, settings  # noqa: E402

DATA = ROOT / "data"
SITE = ROOT / "site"
MEDIA = SITE / "media"
CFG = ROOT / "config" / "deer.json"
THUMB = 1280  # keep full camera resolution where possible so heads/antlers stay readable
CLS = ("buck", "button", "doe", "fawn")
P_DEER = 0.5


def season_of(dt: datetime) -> str:
    """Deer season runs Aug -> Jul. Nov 2026 is the 2026-27 season."""
    y = dt.year if dt.month >= 8 else dt.year - 1
    return f"{y}-{str(y + 1)[2:]}"


def main() -> None:
    photos = active_photos()
    cls = {}
    if (DATA / "deer_class.jsonl").exists():
        for l in (DATA / "deer_class.jsonl").read_text().splitlines():
            r = json.loads(l)
            cls[r["box_id"]] = r
    dets = defaultdict(list)
    for l in (DATA / "detections.jsonl").read_text().splitlines():
        d = json.loads(l)
        if d["photo"] in photos:
            dets[d["photo"]].append(d)
    ex = excluded()
    cams = [c for c in json.loads((DATA / "cameras.json").read_text()) if c["id"] not in ex]
    cfg = json.loads(CFG.read_text()) if CFG.exists() else {"deer": {}, "assign": {}, "camera_names": {}}
    alias = cfg.get("camera_names", {})
    assign = cfg.get("assign", {})

    rows, other = [], Counter()
    for pid, ds in dets.items():
        ph = photos[pid]
        dt = ph["local_dt"]
        boxes = []
        for d in ds:
            c = cls.get(d["box_id"])
            if c is None:
                if d["p_deer"] < 0.3 and d["p"] >= 0.5:
                    other[d["label"]] += 1
                continue
            if d["p_deer"] < P_DEER and c["src"] != "hand":
                continue
            j = int(d["box_id"].rsplit("#", 1)[1])
            boxes.append([*d["bbox"], c["cls"], round(c["conf"], 2), assign.get(d["box_id"]), j,
                          1 if c["src"] == "hand" else 0])
        if not boxes:
            continue
        n = Counter(b[4] for b in boxes)
        rows.append({
            "id": pid, "cam": alias.get(ph["camera"], ph["camera"]), "t": dt.strftime("%Y-%m-%d %H:%M"), "h": dt.hour,
            "n": {k: n.get(k, 0) for k in CLS}, "deer": sorted({b[6] for b in boxes if b[6]}),
            "temp": ph.get("temp_f"), "moon": ph.get("moon"), "wind": ph.get("wind_dir"), "boxes": boxes,
        })
    rows.sort(key=lambda r: r["t"], reverse=True)

    MEDIA.mkdir(parents=True, exist_ok=True)
    keep = set()
    for r in rows:
        out = MEDIA / r["id"]
        keep.add(out.name)
        if out.exists():
            continue
        try:
            im = Image.open(DATA / "raw" / r["id"]).convert("RGB")
            im.thumbnail((THUMB, THUMB))
            im.save(out, "JPEG", quality=72, optimize=True)  # re-encode strips EXIF/GPS
        except Exception:
            pass
    for f in MEDIA.iterdir():
        if f.name not in keep:
            f.unlink()

    cam_out = []
    for c in cams:
        last = c.get("last_seen_ms")
        cam_out.append({"name": alias.get(c["name"], c["name"]), "model": c.get("model"), "battery": c.get("battery"),
                        "signal": c.get("signal"),
                        "last_seen": datetime.fromtimestamp(last / 1000, timezone.utc).isoformat() if last else None})
    now = datetime.now()
    data = {
        "built": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "season": season_of(now),
        "start": settings()["start_date"],
        "photos_total": len(photos),
        "cameras": cam_out,
        "deer": cfg.get("deer", {}),
        "sightings": rows,
        "other": other.most_common(),
    }
    (SITE / "data.json").write_text(json.dumps(data, separators=(",", ":")))
    (SITE / ".nojekyll").touch()
    tot = Counter()
    for r in rows:
        tot.update(r["n"])
    print(f"site: {len(rows)} deer photos from {len(photos)} photos since {data['start']}; boxes {dict(tot)}; "
          f"{len(cfg.get('deer', {}))} named deer")


if __name__ == "__main__":
    main()

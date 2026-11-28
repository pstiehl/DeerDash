"""Build the static Deer Camp dashboard into site/.

    python scripts/build_site.py

Reads   data/photos.jsonl, data/detections.jsonl, data/cameras.json,
        config/deer.json (names, ages, notes, photo -> deer assignments)
Writes  site/index.html, site/data.json, site/media/<photo>.jpg (deer photos only,
        resized, metadata stripped). site/ is what GitHub Pages serves.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SITE = ROOT / "site"
MEDIA = SITE / "media"
CFG = ROOT / "config" / "deer.json"
THUMB = 800
DEER = {"buck", "doe", "fawn"}
P_DEER = 0.6
P_ANTLER = 0.78  # head-crop antler score; see classify.py


def local_dt(s: str | None):
    """photoTimestamp is MMDDYYYYHHMMSS in camera-local time."""
    try:
        return datetime.strptime(s, "%m%d%Y%H%M%S")
    except Exception:
        return None


def main() -> None:
    photos = {}
    for l in (DATA / "photos.jsonl").read_text().splitlines():
        r = json.loads(l)
        photos[r["id"]] = r
    dets = defaultdict(list)
    for l in (DATA / "detections.jsonl").read_text().splitlines():
        d = json.loads(l)
        dets[d["photo"]].append(d)
    cams = json.loads((DATA / "cameras.json").read_text())
    cfg = json.loads(CFG.read_text()) if CFG.exists() else {"deer": {}, "assign": {}, "camera_names": {}}
    cam_alias = cfg.get("camera_names", {})

    def cam_name(n):
        return cam_alias.get(n, n)

    # One row per photo with at least one deer
    rows = []
    for pid, ds in dets.items():
        ph = photos.get(pid)
        if not ph:
            continue
        deer = [d for d in ds if d["p_deer"] >= P_DEER]
        if not deer:
            continue
        dt = local_dt(ph.get("local"))
        if dt is None or dt.year < 2000:
            try:
                dt = datetime.fromisoformat(ph["utc"].replace("Z", "+00:00")).replace(tzinfo=None)
            except Exception:
                continue
        def isb(d):
            if d["box_id"] in cfg.get("assign", {}):
                return cfg["deer"].get(cfg["assign"][d["box_id"]], {}).get("sex", "buck") == "buck"
            return d.get("p_antler", 0) >= P_ANTLER
        c = Counter("buck" if isb(d) else "fawn" if d["label"] == "fawn" else "doe" for d in deer)
        ids = sorted({cfg["assign"][d["box_id"]] for d in deer if d["box_id"] in cfg.get("assign", {})})
        rows.append({
            "id": pid, "cam": cam_name(ph["camera"]), "t": dt.strftime("%Y-%m-%d %H:%M"),
            "h": dt.hour, "bucks": c.get("buck", 0), "does": c.get("doe", 0), "fawns": c.get("fawn", 0),
            "deer": ids, "temp": ph.get("temp_f"), "moon": ph.get("moon"), "wind": ph.get("wind_dir"),
            "boxes": [[*d["bbox"], 1 if isb(d) else 0] for d in deer],
        })
    rows.sort(key=lambda r: r["t"], reverse=True)

    # Resize deer photos into site/media (EXIF stripped by re-encoding)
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
            im.save(out, "JPEG", quality=65, optimize=True)
        except Exception:
            pass
    for f in MEDIA.iterdir():
        if f.name not in keep:
            f.unlink()

    # Other wildlife tally
    other = Counter()
    for pid, ds in dets.items():
        for d in ds:
            if d["p_deer"] < 0.3 and d["p"] >= 0.5:
                other[d["label"]] += 1

    cam_out = []
    for c in cams:
        nm = cam_name(c["name"])
        last = c.get("last_seen_ms")
        cam_out.append({"name": nm, "model": c.get("model"), "battery": c.get("battery"), "signal": c.get("signal"),
                        "last_seen": datetime.fromtimestamp(last / 1000, timezone.utc).isoformat() if last else None})

    data = {
        "built": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "photos_total": len(photos),
        "first": min((p["utc"] or "") for p in photos.values() if p.get("utc"))[:10],
        "last": max((p["utc"] or "") for p in photos.values() if p.get("utc"))[:10],
        "cameras": cam_out,
        "deer": cfg.get("deer", {}),
        "sightings": rows,
        "other": other.most_common(),
    }
    (SITE / "data.json").write_text(json.dumps(data, separators=(",", ":")))
    (SITE / ".nojekyll").touch()
    print(f"site: {len(rows)} deer photos, {len(cfg.get('deer', {}))} named deer, {len(photos)} photos total")


if __name__ == "__main__":
    main()

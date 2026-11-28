"""Make numbered contact sheets of buck sightings for identifying individual deer.

    python scripts/review_sheets.py [--min-antler 0.55] [--out data/cache/review]

Buck boxes are grouped into *visits*: same camera, less than 20 minutes apart.
The sharpest/largest box in each visit becomes one tile. Writes
  <out>/sheet_NN.jpg   30 numbered tiles per sheet
  <out>/visits.json    tile number -> every box_id in that visit
Whoever reviews the sheets (Ada, or anyone) then fills in config/deer.json:
named deer plus "visit:<n>" style assignments, which apply_review.py expands.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-antler", type=float, default=0.55)
    ap.add_argument("--out", default=str(DATA / "cache" / "review"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    photos = {json.loads(l)["id"]: json.loads(l) for l in (DATA / "photos.jsonl").read_text().splitlines()}
    cfg_p = ROOT / "config" / "deer.json"
    assigned = set(json.loads(cfg_p.read_text()).get("assign", {})) if cfg_p.exists() else set()
    boxes = []
    for l in (DATA / "detections.jsonl").read_text().splitlines():
        d = json.loads(l)
        if d["p_deer"] < 0.6 or d.get("p_antler", 0) < a.min_antler or d["box_id"] in assigned:
            continue
        ph = photos.get(d["photo"])
        try:
            t = datetime.strptime(ph["local"], "%m%d%Y%H%M%S")
        except Exception:
            continue
        if t.year < 2000:
            continue
        boxes.append((ph["camera"], t, d))
    boxes.sort(key=lambda x: (x[0], x[1]))
    visits = []
    for cam, t, d in boxes:
        if visits and visits[-1]["cam"] == cam and (t - visits[-1]["end"]).total_seconds() < 1200:
            v = visits[-1]
            v["end"] = t
            v["boxes"].append(d)
        else:
            visits.append({"cam": cam, "start": t, "end": t, "boxes": [d]})
    tiles = []
    for v in visits:
        best = max(v["boxes"], key=lambda d: d["bbox"][2] * d["bbox"][3] * d["w"] * d["h"] * d.get("p_antler", 0))
        tiles.append({"cam": v["cam"], "t": v["start"].strftime("%Y-%m-%d %H:%M"), "best": best,
                      "box_ids": [d["box_id"] for d in v["boxes"]]})
    (out / "visits.json").write_text(json.dumps(
        {i: {k: t[k] for k in ("cam", "t", "box_ids")} | {"best": t["best"]["box_id"]} for i, t in enumerate(tiles)}, indent=0))
    W, H, cols, per = 300, 260, 6, 30
    for s in range(0, len(tiles), per):
        chunk = tiles[s:s + per]
        sheet = Image.new("RGB", (W * cols, H * ((len(chunk) + cols - 1) // cols)), (20, 20, 20))
        dr = ImageDraw.Draw(sheet)
        for k, tl in enumerate(chunk):
            d = tl["best"]
            im = Image.open(DATA / "raw" / d["photo"]).convert("RGB")
            w, h = im.size
            x, y, bw, bh = d["bbox"]
            c = im.crop((int(max(0, (x - .15 * bw) * w)), int(max(0, (y - .3 * bh) * h)),
                         int(min(w, (x + 1.15 * bw) * w)), int(min(h, (y + 1.05 * bh) * h))))
            c.thumbnail((W - 4, H - 22))
            px, py = (k % cols) * W, (k // cols) * H
            sheet.paste(c, (px + 2, py + 2))
            dr.rectangle((px, py + H - 20, px + W, py + H), fill=(0, 0, 0))
            dr.text((px + 4, py + H - 17), f"#{s + k}  {tl['cam']}  {tl['t']}  x{len(tl['box_ids'])}", fill=(255, 220, 0))
        sheet.save(out / f"sheet_{s // per:02d}.jpg", quality=80)
    print(f"{len(boxes)} buck boxes -> {len(visits)} visits -> {(len(tiles) + per - 1) // per} sheets in {out}")


if __name__ == "__main__":
    main()

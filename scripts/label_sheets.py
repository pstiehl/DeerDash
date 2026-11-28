"""Make numbered contact sheets of every deer box, for hand-labelling the deer class.

    python scripts/label_sheets.py [--out data/cache/label] [--per 40] [--cols 8]

Only photos inside the active window (config/settings.json: start_date, cameras)
are used. Writes
  <out>/sheet_NN.jpg  numbered tiles (deer box, padded up so the head and any antlers show)
  <out>/tiles.json    tile number -> box_id
The reviewer then writes data/labels.json: {"<box_id>": "antlered|button|doe|fawn|unsure|notdeer"}
(label_apply.py turns sheet tile numbers into that file).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from deerdash.window import active_photos  # noqa: E402

DATA = ROOT / "data"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DATA / "cache" / "label"))
    ap.add_argument("--per", type=int, default=40)
    ap.add_argument("--cols", type=int, default=8)
    ap.add_argument("--tile", type=int, default=260)
    ap.add_argument("--only-unlabelled", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    photos = active_photos()
    labels = {}
    lp = DATA / "labels.json"
    if lp.exists():
        labels = json.loads(lp.read_text())
    boxes = []
    for l in (DATA / "detections.jsonl").read_text().splitlines():
        d = json.loads(l)
        if d["photo"] not in photos or d["p_deer"] < 0.4:
            continue
        if a.only_unlabelled and d["box_id"] in labels:
            continue
        boxes.append((photos[d["photo"]]["camera_id"], photos[d["photo"]]["local_dt"], d))
    boxes.sort(key=lambda x: (x[0], x[1], x[2]["box_id"]))
    tiles = {i: b[2]["box_id"] for i, b in enumerate(boxes)}
    (out / "tiles.json").write_text(json.dumps(tiles))
    T, cols = a.tile, a.cols
    for s in range(0, len(boxes), a.per):
        chunk = boxes[s:s + a.per]
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (T * cols, (T + 18) * rows), (25, 25, 25))
        dr = ImageDraw.Draw(sheet)
        for k, (cam, t, d) in enumerate(chunk):
            im = Image.open(DATA / "raw" / d["photo"]).convert("RGB")
            w, h = im.size
            x, y, bw, bh = d["bbox"]
            c = im.crop((int(max(0, (x - .08 * bw) * w)), int(max(0, (y - .25 * bh) * h)),
                         int(min(w, (x + 1.08 * bw) * w)), int(min(h, (y + 1.02 * bh) * h))))
            c.thumbnail((T - 4, T - 4), Image.LANCZOS) if max(c.size) > T - 4 else None
            if max(c.size) < T - 4:  # upscale small crops so heads are readable
                f = (T - 4) / max(c.size)
                c = c.resize((max(1, int(c.size[0] * f)), max(1, int(c.size[1] * f))), Image.LANCZOS)
            px, py = (k % cols) * T, (k // cols) * (T + 18)
            sheet.paste(c, (px + 2, py + 2))
            dr.text((px + 4, py + T + 2), f"{s + k}  {photos[d['photo']]['camera']} {t:%m/%d %H:%M}", fill=(255, 220, 0))
        sheet.save(out / f"sheet_{s // a.per:02d}.jpg", quality=88)
    print(f"{len(boxes)} deer boxes -> {(len(boxes) + a.per - 1) // a.per} sheets in {out}")


if __name__ == "__main__":
    main()

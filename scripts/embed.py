"""Embed every deer box in the active window with CLIP ViT-B/16, two views each.

    python scripts/embed.py

body view: the whole deer box (size, build, face length -> doe vs fawn)
head view: top of the box padded upward and enlarged (antlers, buttons, forehead)
Writes data/cache/emb_b16.npz with keys "<box_id>|body" and "<box_id>|head".
Incremental: skips boxes already embedded.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import open_clip
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from deerdash.window import active_photos  # noqa: E402

DATA = ROOT / "data"
OUT = DATA / "cache" / "emb_b16.npz"
ARCH, WEIGHTS = "ViT-B-16", "openai"


def body(im, b):
    W, H = im.size
    x, y, w, h = b
    return im.crop((int(max(0, (x - .05 * w) * W)), int(max(0, (y - .15 * h) * H)),
                    int(min(W, (x + 1.05 * w) * W)), int(min(H, (y + 1.02 * h) * H))))


def head(im, b):
    """Upper part of the box, padded up for antlers. The head can be on either side,
    so keep the full width; CLIP sees antlers/ears well at this crop."""
    W, H = im.size
    x, y, w, h = b
    return im.crop((int(max(0, (x - .08 * w) * W)), int(max(0, (y - .35 * h) * H)),
                    int(min(W, (x + 1.08 * w) * W)), int(min(H, (y + .5 * h) * H))))


def deer_boxes() -> list[dict]:
    photos = active_photos()
    out = []
    for l in (DATA / "detections.jsonl").read_text().splitlines():
        d = json.loads(l)
        if d["photo"] in photos and d["p_deer"] >= 0.4:
            out.append(d)
    return out


def main() -> None:
    old = dict(np.load(OUT)) if OUT.exists() else {}
    todo = [d for d in deer_boxes() if f"{d['box_id']}|body" not in old]
    print(f"{len(todo)} boxes to embed", flush=True)
    if not todo:
        return
    import os
    torch.set_num_threads(int(os.environ.get("DEER_THREADS", len(os.sched_getaffinity(0)))))
    model, _, prep = open_clip.create_model_and_transforms(ARCH, pretrained=WEIGHTS)
    model.eval()
    B = 8
    for s in range(0, len(todo), B):
        chunk = todo[s:s + B]
        ims = []
        for d in chunk:
            im = Image.open(DATA / "raw" / d["photo"]).convert("RGB")
            ims += [prep(body(im, d["bbox"])), prep(head(im, d["bbox"]))]
        with torch.no_grad():
            e = model.encode_image(torch.stack(ims))
            e = (e / e.norm(dim=-1, keepdim=True)).numpy().astype(np.float16)
        for k, d in enumerate(chunk):
            old[f"{d['box_id']}|body"] = e[2 * k]
            old[f"{d['box_id']}|head"] = e[2 * k + 1]
        if (s // B) % 10 == 0:
            print(f"  {s + len(chunk)}/{len(todo)}", flush=True)
            np.savez_compressed(OUT, **old)
    np.savez_compressed(OUT, **old)


if __name__ == "__main__":
    main()

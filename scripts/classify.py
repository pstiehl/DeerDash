"""Classify MegaDetector animal crops: deer (buck / doe / fawn) vs other wildlife.

    python scripts/classify.py

Input   data/cache/md.json      (MegaDetector batch output over data/raw)
Output  data/detections.jsonl   one row per animal box with label + confidence
        data/cache/emb.npy      CLIP embeddings of deer crops (for re-ID / clustering)
Incremental: skips boxes already in detections.jsonl.

Zero-shot CLIP (ViT-B-32, OpenAI weights). Night IR photos are grayscale, so the
prompts say "trail camera" and include infrared wording.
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
DATA = ROOT / "data"
RAW = DATA / "raw"
OUT = DATA / "detections.jsonl"
EMB = DATA / "cache" / "emb.npz"

LABELS = {
    "buck": ["a trail camera photo of a white-tailed deer buck with antlers",
             "an infrared night trail camera photo of a buck deer with antlers"],
    "doe": ["a trail camera photo of an adult female white-tailed deer without antlers",
            "an infrared night trail camera photo of a doe deer"],
    "fawn": ["a trail camera photo of a small young fawn deer",
             "an infrared trail camera photo of a young deer fawn"],
    "raccoon": ["a trail camera photo of a raccoon"],
    "opossum": ["a trail camera photo of an opossum"],
    "turkey": ["a trail camera photo of a wild turkey"],
    "hog": ["a trail camera photo of a wild hog"],
    "coyote": ["a trail camera photo of a coyote"],
    "bobcat": ["a trail camera photo of a bobcat"],
    "squirrel": ["a trail camera photo of a squirrel"],
    "armadillo": ["a trail camera photo of an armadillo"],
    "bird": ["a trail camera photo of a bird"],
    "dog": ["a trail camera photo of a dog"],
    "cat": ["a trail camera photo of a house cat"],
    "rabbit": ["a trail camera photo of a rabbit"],
}
DEER = {"buck", "doe", "fawn"}
# Antlers are small next to the body, so bucks are scored again on the head/top
# part of the box (padded upward) with antler vs. no-antler prompts.
ANTLER = ["a close-up of a deer's head with antlers", "antlers on a buck's head",
          "a deer head with no antlers", "the head of a doe with only ears"]
MIN_CONF = 0.5   # MegaDetector box confidence
MIN_SIDE = 24    # px; smaller boxes are too far away to label


def crop(im: Image.Image, bbox, pad=0.08) -> Image.Image:
    W, H = im.size
    x, y, w, h = bbox
    x0, y0 = max(0, (x - pad * w) * W), max(0, (y - pad * h) * H)
    x1, y1 = min(W, (x + w * (1 + pad)) * W), min(H, (y + h * (1 + pad)) * H)
    # trail-cam info bar at the bottom is never part of the animal
    return im.crop((int(x0), int(y0), int(x1), int(y1)))


def head(im: Image.Image, bbox) -> Image.Image:
    W, H = im.size
    x, y, w, h = bbox
    return im.crop((int(max(0, (x - .1 * w) * W)), int(max(0, (y - .25 * h) * H)),
                    int(min(W, (x + 1.1 * w) * W)), int(min(H, (y + .55 * h) * H))))


def main() -> None:
    md = json.loads((DATA / "cache" / "md.json").read_text())
    done = set()
    if OUT.exists():
        done = {json.loads(l)["box_id"] for l in OUT.read_text().splitlines()}
    torch.set_num_threads(max(1, torch.get_num_threads()))
    model, _, prep = open_clip.create_model_and_transforms("ViT-B-32", pretrained="openai")
    tok = open_clip.get_tokenizer("ViT-B-32")
    model.eval()
    names, prompts = [], []
    for k, ps in LABELS.items():
        for p in ps:
            names.append(k)
            prompts.append(p)
    with torch.no_grad():
        t = model.encode_text(tok(prompts))
        t = t / t.norm(dim=-1, keepdim=True)
        ta = model.encode_text(tok(ANTLER))
        ta = ta / ta.norm(dim=-1, keepdim=True)
    keys = list(LABELS)
    idx = {k: [i for i, n in enumerate(names) if n == k] for k in keys}

    old = dict(np.load(EMB)) if EMB.exists() else {}
    jobs = []
    for img in md["images"]:
        pid = Path(img["file"]).name
        for j, d in enumerate(img.get("detections") or []):
            if d["category"] != "1" or d["conf"] < MIN_CONF:
                continue
            bid = f"{pid}#{j}"
            if bid not in done:
                jobs.append((pid, j, bid, d))
    print(f"{len(jobs)} new animal boxes", flush=True)
    rows, embs = [], {}
    B = 32
    for s in range(0, len(jobs), B):
        chunk, ims, heads = [], [], []
        for pid, j, bid, d in jobs[s:s + B]:
            try:
                im = Image.open(RAW / pid).convert("RGB")
            except Exception:
                continue
            c = crop(im, d["bbox"])
            if min(c.size) < MIN_SIDE:
                continue
            chunk.append((pid, j, bid, d, im.size))
            ims.append(prep(c))
            heads.append(prep(head(im, d["bbox"])))
        if not ims:
            continue
        with torch.no_grad():
            e = model.encode_image(torch.stack(ims))
            e = e / e.norm(dim=-1, keepdim=True)
            logits = (100 * e @ t.T).softmax(dim=-1).numpy()
            eh = model.encode_image(torch.stack(heads))
            eh = eh / eh.norm(dim=-1, keepdim=True)
            ant = (100 * eh @ ta.T).softmax(dim=-1)[:, :2].sum(dim=-1).numpy()
        for (pid, j, bid, d, size), lg, ev, pa in zip(chunk, logits, e.numpy(), ant):
            probs = {k: float(lg[idx[k]].sum()) for k in keys}
            lab = max(probs, key=probs.get)
            deer_p = sum(probs[k] for k in DEER)
            rows.append({"box_id": bid, "photo": pid, "bbox": [round(v, 4) for v in d["bbox"]],
                         "md_conf": round(d["conf"], 3), "label": lab, "p": round(probs[lab], 3),
                         "p_deer": round(deer_p, 3), "p_buck": round(probs["buck"], 3), "p_antler": round(float(pa), 3),
                         "w": size[0], "h": size[1]})
            if deer_p >= 0.5:
                embs[bid] = ev.astype(np.float16)
        # append every batch so an interrupted run resumes where it stopped
        with OUT.open("a") as f:
            for r in rows[-len(chunk):]:
                f.write(json.dumps(r) + "\n")
        if (s // B) % 20 == 0:
            print(f"  {s + len(chunk)}/{len(jobs)}", flush=True)
            old.update(embs)
            np.savez_compressed(EMB, **old)
    old.update(embs)
    np.savez_compressed(EMB, **old)
    from collections import Counter
    print("labels:", Counter(r["label"] for r in rows).most_common())


if __name__ == "__main__":
    sys.exit(main())

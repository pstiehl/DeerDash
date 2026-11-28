"""Sort every deer box into buck (antlered) / button buck / doe / fawn.

    python scripts/deer_class.py [--cv]

How it learns ("training the eye"):
  config/labels.json holds hand labels, box_id -> buck|button|doe|fawn|unsure|notdeer.
  They come from Ada's review sheets and from corrections made on the dashboard
  (Help train tab -> Copy my edits -> send to Ada). Every new label makes it better.
  A small logistic-regression head is trained on CLIP ViT-B/16 embeddings of two
  views of each deer (whole body + head close-up, see embed.py) and then labels
  every box. A hand label always wins over the model.

Writes data/deer_class.jsonl: {"box_id", "cls", "conf", "src": "hand"|"model", "p": {...}}
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))
from embed import OUT as EMB, deer_boxes  # noqa: E402

LABELS = ROOT / "config" / "labels.json"
OUT = ROOT / "data" / "deer_class.jsonl"
CLASSES = ["buck", "button", "doe", "fawn"]
MIN_PER_CLASS = 8  # a class needs this many hand labels before the model predicts it


# Zero-shot "hints" added to the embeddings: how much each view looks like these phrases.
PROMPTS = ["a deer with antlers on its head", "a buck with a rack of antlers", "a spike buck with small antlers",
           "a deer head with no antlers, only ears", "a doe's head", "a young fawn deer",
           "an adult female deer", "a small young deer with a short face"]
_T = None


def text_emb() -> np.ndarray:
    global _T
    if _T is None:
        import open_clip
        import torch
        from embed import ARCH, WEIGHTS
        m, _, _ = open_clip.create_model_and_transforms(ARCH, pretrained=WEIGHTS)
        tok = open_clip.get_tokenizer(ARCH)
        with torch.no_grad():
            t = m.encode_text(tok(PROMPTS))
        _T = (t / t.norm(dim=-1, keepdim=True)).numpy().astype(np.float32)
    return _T


def features(E: dict, bid: str) -> np.ndarray | None:
    b, h = E.get(f"{bid}|body"), E.get(f"{bid}|head")
    if b is None or h is None:
        return None
    b, h = b.astype(np.float32), h.astype(np.float32)
    T = text_emb()
    return np.concatenate([b, h, 10 * (h @ T.T), 10 * (b @ T.T)])


def burst_links(boxes: list[dict]) -> dict[str, list[str]]:
    """Trail cams fire bursts: the same deer in nearly the same spot a few seconds/minutes apart.
    Link boxes on the same camera within 3 minutes that overlap well, so a clear frame
    can vote for a blurry one."""
    from deerdash.window import active_photos
    ph = active_photos()
    by_cam = {}
    for d in boxes:
        p = ph.get(d["photo"])
        if p:
            by_cam.setdefault(p["camera_id"], []).append((p["local_dt"], d))
    links = {d["box_id"]: [d["box_id"]] for d in boxes}

    def iou(a, b):
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
        iy = max(0, min(ay + ah, by + bh) - max(ay, by))
        i = ix * iy
        return i / (aw * ah + bw * bh - i + 1e-9)

    for items in by_cam.values():
        items.sort(key=lambda x: x[0])
        for i, (t, d) in enumerate(items):
            for t2, d2 in items[i + 1:]:
                if (t2 - t).total_seconds() > 180:
                    break
                if d2["photo"] != d["photo"] and iou(d["bbox"], d2["bbox"]) > 0.4:
                    links[d["box_id"]].append(d2["box_id"])
                    links[d2["box_id"]].append(d["box_id"])
    return links


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cv", action="store_true", help="print cross-validated accuracy")
    a = ap.parse_args()
    E = dict(np.load(EMB))
    hand = json.loads(LABELS.read_text()) if LABELS.exists() else {}
    boxes = deer_boxes()
    train = [(bid, c) for bid, c in hand.items() if c in CLASSES and features(E, bid) is not None]
    n = Counter(c for _, c in train)
    classes = [c for c in CLASSES if n[c] >= MIN_PER_CLASS]
    train = [(b, c) for b, c in train if c in classes]
    X = np.stack([features(E, b) for b, _ in train])
    y = np.array([c for _, c in train])
    clf = LogisticRegression(C=3.0, max_iter=5000, class_weight="balanced")
    print(f"training on {len(train)} hand labels: {dict(n)}", flush=True)
    if a.cv:
        from sklearn.metrics import classification_report, confusion_matrix
        p = cross_val_predict(clf, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=0))
        print(classification_report(y, p))
        print(classes)
        print(confusion_matrix(y, p, labels=classes))
    clf.fit(X, y)
    probs = {}
    for d in boxes:
        f = features(E, d["box_id"])
        if f is not None:
            probs[d["box_id"]] = clf.predict_proba(f[None])[0]
    links = burst_links(boxes)
    rows = []
    for d in boxes:
        bid = d["box_id"]
        h = hand.get(bid)
        if h == "notdeer" or bid not in probs:
            continue
        # average with linked burst frames; a hand-labelled neighbour counts as certain
        votes = []
        for o in links[bid]:
            if hand.get(o) in classes:
                votes.append(np.eye(len(clf.classes_))[list(clf.classes_).index(hand[o])])
            elif o in probs:
                votes.append(probs[o])
        pr = dict(zip(clf.classes_, np.mean(votes, axis=0)))
        pr = {k: round(float(v), 3) for k, v in pr.items()}
        if h in CLASSES:
            rows.append({"box_id": bid, "cls": h, "conf": 1.0, "src": "hand", "p": pr})
            continue
        cls = max(pr, key=pr.get)
        rows.append({"box_id": bid, "cls": cls, "conf": pr[cls], "src": "model", "p": pr})
    with OUT.open("w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print("classes:", Counter(r["cls"] for r in rows).most_common(),
          "| hand:", sum(r["src"] == "hand" for r in rows), flush=True)


if __name__ == "__main__":
    main()

"""Apply edits copied from the dashboard ("Copy my edits") to the config files.

    python scripts/apply_edits.py edits.json

edits.json (what the dashboard copies):
  {"deer":  {"B06": {"name": "Big Ten", "age": "4.5", "notes": "..."},
             "N1700000000": {"name": "New buck", "sex": "buck", "new": true}},
   "boxes": {"<box_id>": {"cls": "button", "deer": "B06"}}}

* deer  -> config/deer.json "deer" (new ids get a permanent B/D number)
* cls   -> config/labels.json (hand labels the classifier trains on)
* deer  -> config/deer.json "assign" ("" or null removes the match)
Then rerun deer_class.py + build_site.py (the GitHub Action does this on push).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "deer.json"
LABELS = ROOT / "config" / "labels.json"
VALID = {"buck", "button", "doe", "fawn", "unsure", "notdeer"}
FIELDS = {"name", "sex", "age", "age_season", "notes", "desc", "cover", "antlers"}


def main() -> None:
    ed = json.loads(Path(sys.argv[1]).read_text())
    cfg = json.loads(CFG.read_text())
    labels = json.loads(LABELS.read_text()) if LABELS.exists() else {}
    deer, assign = cfg.setdefault("deer", {}), cfg.setdefault("assign", {})
    renum = {}
    for did, v in (ed.get("deer") or {}).items():
        if did not in deer and v.get("new"):
            pre = "B" if v.get("sex", "buck") in ("buck", "button") else "D"
            n = 1 + max([int(k[1:]) for k in deer if k[:1] == pre and k[1:].isdigit()] or [0])
            renum[did] = f"{pre}{n:02d}"
            did = renum[did]
        deer.setdefault(did, {}).update({k: v[k] for k in FIELDS if k in v})
    nl = na = 0
    for bid, v in (ed.get("boxes") or {}).items():
        if v.get("cls") in VALID:
            labels[bid] = v["cls"]
            nl += 1
        if "deer" in v:
            d = renum.get(v["deer"], v["deer"])
            if d:
                assign[bid] = d
            else:
                assign.pop(bid, None)
            na += 1
    CFG.write_text(json.dumps(cfg, indent=1, sort_keys=True) + "\n")
    LABELS.write_text(json.dumps(dict(sorted(labels.items())), indent=0) + "\n")
    print(f"deer updated: {len(ed.get('deer') or {})} ({len(renum)} new) | labels: {nl} | matches: {na}")


if __name__ == "__main__":
    main()

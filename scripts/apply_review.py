"""Expand visit-level IDs from a review into box-level assignments in config/deer.json.

    python scripts/apply_review.py review.json

review.json: {"B01": [3, 17, 42], "B02": [5, 6]}  (tile numbers from visits.json)
Every box in each listed visit is assigned to that deer. Existing assignments are kept.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "deer.json"
VISITS = ROOT / "data" / "cache" / "review" / "visits.json"


def main() -> None:
    review = json.loads(Path(sys.argv[1]).read_text())
    visits = json.loads(VISITS.read_text())
    cfg = json.loads(CFG.read_text())
    n = 0
    for deer_id, tiles in review.items():
        for t in tiles:
            for bid in visits[str(t)]["box_ids"]:
                cfg["assign"].setdefault(bid, deer_id)
                n += 1
    CFG.write_text(json.dumps(cfg, indent=1, sort_keys=True))
    print(f"assigned {n} boxes")


if __name__ == "__main__":
    main()

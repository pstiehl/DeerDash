"""Run MegaDetector on images in data/raw that are not yet in data/cache/md.json.

    python scripts/detect_new.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
MD = ROOT / "data" / "cache" / "md.json"
MODEL = "mdv1000-spruce"


def main() -> None:
    done = {}
    if MD.exists():
        done = json.loads(MD.read_text())
    have = {Path(i["file"]).name for i in done.get("images", [])}
    todo = [p for p in RAW.glob("*") if p.name not in have] if RAW.exists() else []
    print(f"{len(todo)} new images to scan")
    if not todo:
        return
    with tempfile.TemporaryDirectory() as td:
        lst = Path(td) / "files.json"
        lst.write_text(json.dumps([str(p) for p in todo]))
        out = Path(td) / "out.json"
        subprocess.run([sys.executable, "-m", "megadetector.detection.run_detector_batch", MODEL,
                        str(lst), str(out), "--quiet"], check=True)
        new = json.loads(out.read_text())
    for i in new["images"]:
        i["file"] = Path(i["file"]).name
    if done:
        done["images"] += new["images"]
    else:
        done = new
    MD.parent.mkdir(parents=True, exist_ok=True)
    MD.write_text(json.dumps(done))
    print(f"md.json now covers {len(done['images'])} images")


if __name__ == "__main__":
    main()

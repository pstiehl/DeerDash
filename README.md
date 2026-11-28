# Pin Oak Deer Camp Dashboard (DeerDash)

A deer camp dashboard built from the Tactacam Reveal cameras on the property.
It shows every deer on camera, which camera saw it and when, and keeps a running
profile for each named deer (name, estimated age, notes, every photo).

**Live dashboard:** https://pstiehl.github.io/DeerDash/

## How it works

```mermaid
flowchart LR
  A[Reveal account<br/>hunting-club cameras] -->|sync_reveal.py| B[photos since start_date]
  B -->|detect_new.py<br/>MegaDetector| C[animal boxes]
  C -->|classify.py + embed.py<br/>CLIP| D[deer boxes + embeddings]
  D -->|deer_class.py<br/>trained on hand labels| E[buck / button buck / doe / fawn]
  E -->|build_site.py| F[site/ → GitHub Pages]
  G[config/labels.json<br/>config/deer.json] --> E & F
```

1. **Sync** (`scripts/sync_reveal.py`) signs in to Reveal the same way the Reveal web portal does and pulls new photos.
   It only keeps photos on or after `start_date` in `config/settings.json` (cameras were moved before this season,
   so older photos are noise) and skips cameras in `exclude_cameras` (the 1904 camera at the Little Rock house and
   last season's Tower/51 units). Read-only: it never changes camera settings.
2. **Detect** (`scripts/detect_new.py`) runs [MegaDetector](https://github.com/agentmorris/MegaDetector) to find animals.
3. **Classify** (`scripts/classify.py`) separates deer from raccoons, hogs, turkeys and so on. `scripts/embed.py` then
   embeds each deer twice: the whole body (size, face length) and a head close-up (antlers, buttons, forehead shape).
4. **Sort deer** (`scripts/deer_class.py`) labels every deer **buck** (antlered), **button buck**, **doe** or **fawn**.
   It is trained on hand labels in `config/labels.json`, from Ada's review and from corrections people make on the
   dashboard. A hand label always wins over the model. A class needs 8+ hand labels before the model predicts it.
5. **Build** (`scripts/build_site.py`) writes `site/data.json` and resized deer photos (metadata stripped).

A GitHub Action (`.github/workflows/update.yml`) runs every step **twice a day, ready by about 5am and 2pm Central** (before the morning and evening hunts), and again whenever
`config/` changes, then publishes to the `gh-pages` branch. Run it any time from **Actions → update-dashboard → Run workflow**.

## Naming deer and teaching the sorter

* **Dashboard**: click a buck to rename him, set his rack and age, or add notes. Open any photo to fix a label
  (buck / button buck / doe / fawn) or match a buck to a name ("+ New buck…" creates one). The **Help train** tab
  shows the deer the sorter is least sure about, plus every fawn, for quick tapping.
  Edits save in your browser. **Copy my edits** and paste them to Ada, who runs
  `python scripts/apply_edits.py edits.json` and opens a PR. Merging it retrains and republishes.
* **Seasons**: a buck keeps his ID and name year to year. `age` is stored with `age_season`, and the dashboard rolls the
  age forward each season. Next fall, new racks get matched to existing profiles.
* `config/deer.json`: named deer (`deer`) and box → deer matches (`assign`). `config/labels.json`: hand labels.

## Privacy

* The Reveal login is stored only as GitHub Actions secrets (`REVEAL_EMAIL`, `REVEAL_PASSWORD`). It is never committed.
* GPS coordinates from the cameras are **never** written to the repo or the site.
* Raw full-size photos stay out of git (`data/raw/` is ignored).

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install --extra-index-url https://download.pytorch.org/whl/cpu torch torchvision
pip install -r requirements.txt
export REVEAL_EMAIL=... REVEAL_PASSWORD=...
python scripts/sync_reveal.py && python scripts/detect_new.py && python scripts/classify.py && python scripts/build_site.py
python -m http.server -d site 8000   # open http://localhost:8000
```

*Unofficial. Not affiliated with Tactacam. The Reveal portal API can change without notice.*

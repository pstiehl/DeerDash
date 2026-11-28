# DeerDash 🦌

A deer camp dashboard built from the Tactacam Reveal cameras on the property.
It shows every deer on camera, which camera saw it and when, and keeps a running
profile for each named deer (name, estimated age, notes, every photo).

**Live dashboard:** https://pstiehl.github.io/DeerDash/

## How it works

```mermaid
flowchart LR
  A[Reveal account<br/>all cameras] -->|sync_reveal.py| B[photo index + images]
  B -->|detect_new.py<br/>MegaDetector| C[animal boxes]
  C -->|classify.py<br/>CLIP| D[buck / doe / fawn / other]
  D -->|build_site.py| E[site/ → GitHub Pages]
  F[config/deer.json<br/>names, ages, matches] --> E
```

1. **Sync** (`scripts/sync_reveal.py`) signs in to Reveal the same way the Reveal web portal does
   and pulls new photos from every camera. This is read-only, and it never changes camera settings.
2. **Detect** (`scripts/detect_new.py`) runs [MegaDetector](https://github.com/agentmorris/MegaDetector)
   to find animals, people and vehicles in each photo. Empty frames are dropped.
3. **Classify** (`scripts/classify.py`) labels each animal: buck, doe, fawn, raccoon, turkey, hog,
   coyote and so on.
4. **Build** (`scripts/build_site.py`) writes the dashboard to `site/`. Only deer photos are published,
   resized and with photo metadata stripped.

A GitHub Action (`.github/workflows/update.yml`) runs all four steps **once a day (about 6:15am Eastern)** and publishes
the result to the `gh-pages` branch. You can also run it any time from **Actions → update-dashboard → Run workflow**.

## Deer profiles

`config/deer.json` holds the named deer and which photos belong to them:

```json
{
  "deer": {"B01": {"name": "Big Nine", "sex": "buck", "age": "4.5", "age_why": "...", "desc": "..."}},
  "assign": {"<photoId>#<box>": "B01"},
  "camera_names": {"51": "Fifty-One", "TOWER": "Tower"}
}
```

* Change a name or age directly on the dashboard. Edits save in your browser.
  Click **Copy my edits** and send them to Ada to make them permanent for everyone.
* Or edit `config/deer.json` on GitHub. The dashboard rebuilds itself after the change.

Ages are estimated from body and antler features in the photos. Treat them as a starting point, not a final answer.
Does mostly can't be told apart from trail-cam photos, so the zoo focuses on bucks. Doe and fawn counts still show on every camera.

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

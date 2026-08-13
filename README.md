# Cajon Valley USD — Trustee Voting Record

A static, shareable website that lets voters click a school board trustee and see
**every recorded vote** they've made, each linked to the exact timestamped moment
in the official meeting video. Data is pulled straight from Cajon Valley Union
School District's [BoardDocs](https://go.boarddocs.com/ca/cvusd/Board.nsf/vpublic?open)
archive — **299 meetings back to 2014, ~3,200 votes.**

## How it works

BoardDocs has an undocumented-but-stable API behind the public site. `boarddocs.py`:

1. Pulls the full **meetings list** (`BD-GetMeetingsList`).
2. Downloads each meeting's **approved minutes** as HTML (`BD-GetMinutes`), caching
   them in `data/minutes/` so re-runs are cheap and resumable.
3. Parses the votes (motion / second / Aye / Nay / Abstain), aligns each to its
   timestamped YouTube link, and **discovers the board roster per meeting** — so a
   2016 vote shows 2016's trustees and each person's record starts when they joined.
4. Writes `docs/data.json` + `docs/data.js`.

```
boarddocs.py        ← the pipeline (fetch + parse + build)
data/
  meetings_list.json  ← cached list of all meetings
  minutes/*.html      ← cached raw minutes (one per meeting)
docs/                 ← the static website (host or open index.html)
  ├─ index.html  styles.css  app.js
  ├─ trustees.js  ← EDIT: photos, seats, term dates, ballot status
  ├─ data.js      ← generated — do not edit
  └─ photos/      ← optional trustee headshots
parse.py            ← legacy: parse hand-saved PDFs in data/pdfs/ (not needed now)
```

## Commands

```bash
python3 boarddocs.py          # fetch any missing minutes, then rebuild data
python3 boarddocs.py fetch    # only download/cache minutes
python3 boarddocs.py build    # only re-parse cached minutes -> docs/data.js
python3 boarddocs.py list     # refresh the meetings list
```

New meetings posted to BoardDocs are picked up automatically the next time you run
`python3 boarddocs.py` (only the new ones download; everything else is cached).

## Run locally

```bash
cd docs && python3 -m http.server 8777
```
Open http://localhost:8777 . (Opening `index.html` directly from disk also works —
data is loaded via `data.js`, not `fetch`.)

## Fill in trustee profiles

Edit `docs/trustees.js` — seat, `termEnds`, `upForElection: true/false`, and an
optional `photo` filename (drop the image in `docs/photos/`). Tenure years, vote
counts, and split votes are all derived automatically.

## Deploy (free, public)

This repo is GitHub Pages-ready: the website lives in `docs/`, so on GitHub enable
**Settings → Pages → Deploy from branch → main → /docs**. Or drag the `docs/` folder
onto **Netlify Drop** for an instant URL.

## Vote formats parsed

CVUSD minutes record votes three different ways over the years; `boarddocs.py`
handles all three:

1. **Widget block** — `Motion by X, second by Y` / `Final Resolution: …` /
   `Aye: name, …` and **`Noes: name, …`** (also `No:` / `Noe:` / `Nay:`) /
   `Abstain: …`. **`Noes:` is the board's primary way of recording No votes** and is
   the single most important label to parse — it appears 200+ times.
2. **Roll Call Vote** — `Roll Call Vote:` then one member per line: `Miller - Nay`,
   `Clark-Mejia – Aye`, … then `Motion passes 4-1`.
3. **"Votes:" block** — `Votes:` then `Anthony Carnevale - Aye`, … / `Final Resolution: …`.

All three must be parsed to get a true record. (An earlier version read only the
`Aye:` line of format 1 and so wrongly reported many split votes as unanimous.)

## Notes

- Non-unanimous votes (Nays + abstentions) are surfaced on the homepage "Split votes"
  section and each trustee's "Split votes" filter.
- **Motions / seconds** counts reveal who drives the agenda even when votes are
  unanimous.
- Deferred (v2): attributing spoken **comments** to each trustee/vote via the video
  transcripts — the per-vote timestamps give us a clean hook to do this later.

## Requirements

`python3`. Fetching/building uses only the standard library; the legacy `parse.py`
PDF path additionally needs `pdfplumber`.

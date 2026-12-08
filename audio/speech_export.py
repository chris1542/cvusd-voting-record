#!/usr/bin/env python3
"""
Phase 4, step 7: publish trustee speech from the meeting audio -> docs/speech.js

    .venv/bin/python audio/speech_export.py      (after name.py; standard library only)

A "passage" is a run of Whisper words that name.py's speaker naming gives to one trustee,
with no pause over 1.5 s. Only what is safe to show is published:
  - meetings whose local file is exactly the YouTube upload (recordings.json
    youtube_match), so every passage links to the right second of the public video.
    This leaves out 2023 (Jo Alegria has no voice profile, so her speech could be
    misnamed), 4/22/24 (candidate interviews) and Aug-Nov 2026 (YouTube not yet checked).
  - passages of 8+ words. Measured on the 19 meetings with near-verbatim minutes
    (leave-one-out): 97.8% of shown words are correctly attributed, 94% of trustee
    words kept; shorter fragments at speaker changes are where most errors are.
  - not during public comment, closed session, student, personnel or recognition items
    (remarks.SENSITIVE_RE on the minutes' timestamped agenda lines, where they exist).
  - where near-verbatim minutes exist: dropped if the minutes give 20%+ of the passage's
    aligned words to someone else, or 3+ words to a non-trustee.
  - only within the trustee's tenure (+-45 days), as in remarks.py.
Everything is labeled as an automatic transcript on the site.
"""
import bisect, json, re, sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import boarddocs as B
from remarks import SENSITIVE_RE

W = ROOT / "audio_work"
OUT = ROOT / "docs" / "speech.js"
MIN_WORDS, MAX_PAUSE, GAP = 8, 1.5, 1.0


def turn_index(diar):
    turns = sorted(diar)
    return turns, [t[0] for t in turns]


def speaker_at(turns, starts, t):
    """Same rule as match.turn_at: the turn containing t, else the nearest within GAP s."""
    i = bisect.bisect_right(starts, t) - 1
    best, dist = None, GAP
    for j in range(max(0, i - 8), min(len(turns), i + 8)):
        s, e, c = turns[j]
        if s <= t <= e:
            return c
        d = min(abs(t - s), abs(t - e))
        if d < dist:
            best, dist = c, d
    return best


def passages(d, name):
    turns, starts = turn_index(json.loads((W / f"{d}.diar.json").read_text())["turns"])
    out, cur = [], None
    for seg in json.loads((W / f"{d}.whisper.json").read_text())["segments"]:
        for w in seg.get("words", []):
            who = name.get(speaker_at(turns, starts, (w["start"] + w["end"]) / 2))
            if cur and who == cur["s"] and w["start"] - cur["e"] <= MAX_PAUSE:
                cur["w"].append(w["word"]); cur["e"] = w["end"]
            else:
                if cur and cur["s"]:
                    out.append(cur)
                cur = {"s": who, "b": w["start"], "e": w["end"], "w": [w["word"]]}
    if cur and cur["s"]:
        out.append(cur)
    return out


def sensitive_windows(meeting_id):
    """(start, end) seconds of agenda items the remarks rules leave out, from the minutes."""
    files = list((ROOT / "data" / "minutes").glob(f"*_{meeting_id}.html"))
    if not files:
        return []
    lines, _ = B.html_to_lines(files[0].read_text())
    marks, section = [], ""
    for l in lines:
        if re.match(r"^\d+\.\s", l["text"]):
            section = l["text"]
        if l.get("t") is not None:
            marks.append((l["t"], bool(SENSITIVE_RE.search(l["text"]) or SENSITIVE_RE.search(section))))
    marks.sort()
    return [(t, marks[i + 1][0] if i + 1 < len(marks) else 10 ** 6) for i, (t, bad) in enumerate(marks) if bad]


def key_veto(key, p):
    lo = bisect.bisect_left(key, (p["b"] - 0.01,))
    agree = other = nontr = 0
    for s, e, truth in key[lo:]:
        if s > p["e"] + 0.01:
            break
        if truth == p["s"]:
            agree += 1
        else:
            other += 1
            nontr += truth.startswith("OTHER:")
    n = agree + other
    return nontr >= 3 or (n >= 3 and other / n >= 0.2)


def main():
    data = json.loads((ROOT / "docs" / "data.json").read_text())
    by_id = {m["id"]: m for m in data["meetings"]}
    tenure = {t["name"]: (date.fromisoformat(t["first"]) - timedelta(days=45),
                          date.fromisoformat(t["last"]) + timedelta(days=45)) for t in data["trustees"]}
    rec = {f["file"]: f for f in json.loads((ROOT / "data" / "recordings.json").read_text())["files"]}
    manifest = json.loads((W / "manifest.json").read_text())
    speakers, meetings, report = [], {}, []
    for j in sorted(manifest, key=lambda j: j["name"]):
        d, yt = j["name"], rec[j["file"]].get("youtube_match")
        ms = [by_id[i] for i in j["meeting_ids"] if i in by_id]
        m = next((x for x in ms if x.get("video") and yt and yt in x["video"]), None)
        if not m or not (W / f"{d}.named.json").exists():
            report.append(f"{d}: held back (no verified YouTube match)"); continue
        named = json.loads((W / f"{d}.named.json").read_text())
        name = {c: v["trustee"] for c, v in named["clusters"].items() if v["trustee"]}
        windows = sensitive_windows(m["id"])
        kf = W / f"{d}.key.json"
        key = sorted(tuple(k) for k in json.loads(kf.read_text())["words"]) if kf.exists() else None
        day = date.fromisoformat(m["date"])
        segs, drop = [], {"short": 0, "sensitive": 0, "minutes disagree": 0, "outside tenure": 0}
        for p in passages(d, name):
            if len(p["w"]) < MIN_WORDS:
                drop["short"] += 1; continue
            if any(a <= p["b"] < b or a < p["e"] <= b for a, b in windows):
                drop["sensitive"] += 1; continue
            if key and key_veto(key, p):
                drop["minutes disagree"] += 1; continue
            lo, hi = tenure.get(p["s"], (date.max, date.min))
            if not lo <= day <= hi:
                drop["outside tenure"] += 1; continue
            if p["s"] not in speakers:
                speakers.append(p["s"])
            text = re.sub(r"\s+", " ", "".join(p["w"])).strip()
            segs.append([speakers.index(p["s"]), int(p["b"]), text])
        meetings[d] = {"mid": m["id"], "date": m["date"], "name": m["name"], "video": m["video"],
                       "keyed": bool(key), "segs": segs}
        report.append(f"{d}: {len(segs)} passages kept; dropped {drop}")
    dates = sorted(v["date"] for v in meetings.values())
    out = {"generated": date.today().isoformat(), "speakers": speakers,
           "coverage": f"Covers {len(meetings)} meetings ({dates[0][:7]} to {dates[-1][:7]}) whose YouTube video is exactly the "
                       "recording that was transcribed. Other meetings are not included yet.",
           "meetings": meetings}
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text("window.SPEECH = " + json.dumps(out, separators=(",", ":"), ensure_ascii=False) + ";\n")
    tmp.rename(OUT)
    print("\n".join(report))
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB), {sum(len(v['segs']) for v in meetings.values())} passages")


if __name__ == "__main__":
    main()

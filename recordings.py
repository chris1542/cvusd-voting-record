#!/usr/bin/env python3
"""Phase 0: match each local meeting recording to its BoardDocs meeting.

    python3 recordings.py ["board meeting"]

Reads the recordings folder (default: ./board meeting), data/meetings_list.json and
data/youtube_lengths.json. Writes:
    data/recordings.json   one row per file (machine-readable manifest)
    data/recordings.md     the same as a readable table, plus coverage gaps

Matching, in order:
  1. A hand-written OVERRIDE for the file (every non-mechanical decision, with reason).
  2. The date in the filename. If no meeting is on that date, the day before/after.
  3. If several meetings are candidates, the one whose YouTube video is exactly the
     same length as the file. (Every file with a YouTube counterpart matched to the
     second, so the local files are the same files that were uploaded.)
  4. Otherwise all candidates are listed and confidence is "low".
Never invents a meeting id: files with no BoardDocs meeting get an empty list.

Standard library only; needs ffprobe (brew install ffmpeg).
"""
import json, re, subprocess, sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
FOLDER = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "board meeting"
LIST = ROOT / "data" / "meetings_list.json"
YT = ROOT / "data" / "youtube_lengths.json"
OUT_JSON = ROOT / "data" / "recordings.json"
OUT_MD = ROOT / "data" / "recordings.md"
PT = ZoneInfo("America/Los_Angeles")
MEDIA = {".mp4", ".mov", ".mp3", ".m4a", ".wav", ".mkv"}

# Roles:
#   published   same file as the YouTube upload linked from the minutes (length matches)
#   full        whole meeting, no YouTube video to compare against
#   raw-part    one part of an unedited (e.g. Zoom) recording; see `part`
#   alt-version another version of a meeting that already has a recording
#   partial     only part of the meeting
#   clip        short excerpt (a few minutes), not a meeting recording
#   audio-only  audio file, no video
OVERRIDES = {
    "1 of 2 - 10.8.24 Board Meeting Recording.mp4": dict(
        meeting_ids=["D9NN5N592A70", "CXNSV46AC5E3"], role="raw-part", part="1/2",
        confidence="medium",
        note="Runs about 3:12-4:36pm: the joint workshop with the Personnel Commission "
             "(3:33-3:54pm) and the start of the regular meeting (4:30pm)."),
    "2 of 2 10.8.24 Board Meeting Recording.mp4": dict(
        meeting_ids=["CXNSV46AC5E3"], role="raw-part", part="2/2", confidence="high",
        note="Runs about 4:49-7:48pm. Regular meeting adjourned 7:45pm."),
    "CVUSD_BM_20241008.mov": dict(
        meeting_ids=["CXNSV46AC5E3"], role="alt-version", confidence="medium",
        note="Shorter (2.1 h) version of the 10/8/24 regular meeting. The two raw parts "
             "also cover it. No YouTube video id in the minutes to tell which is published."),
    "1 of 2 GMT20241217-232910_Recording_1280x720 .mp4": dict(
        meeting_ids=["CXNSJL6AC15F"], role="raw-part", part="1/2", confidence="high",
        note="Unedited Zoom recording, 6.8 h. The published (YouTube) version is "
             "CVUSD_BM_20241217.mov."),
    "2 of 2 GMT20241218-061607_Recording_1280x720 .mp4": dict(
        meeting_ids=["CXNSJL6AC15F"], role="raw-part", part="2/2", confidence="high",
        note="Unedited Zoom recording, last 41 min (started 10:16pm). Meeting adjourned 11:19pm."),
    "CVUSD_BM_2023 08 13 2024.mp4": dict(
        date="2024-08-13", meeting_ids=["CXNQY76A4C8E"], role="full", confidence="high",
        note="Filename says 2023, but it is 8/13/2024. It was created at 4:21pm on 8/13/24, "
             "and its 5.7 h fits the 4:31-10:01pm meeting. Longer than CVUSD_BM_20240813.mp4 "
             "(3.9 h). Which one was published is unknown."),
    "CVUSD_BM_20240813.mp4": dict(
        meeting_ids=["CXNQY76A4C8E"], role="alt-version", confidence="high",
        note="Shorter (3.9 h) version of 8/13/24. See 'CVUSD_BM_2023 08 13 2024.mp4'."),
    "Board Meeting 041525 Edit Compressed (1).mp4": dict(
        meeting_ids=["DC3RJC6CFAC3"], role="partial", confidence="high",
        note="Only 23 min. Identical in length to the YouTube video linked from the 4/15/25 "
             "minutes, so the published video itself is partial. No full recording here."),
    "CVUSD_SBM_20250624.mov": dict(
        meeting_ids=["DC4THV762C4D"], role="full", confidence="medium",
        note="Filename says SBM (special), but BoardDocs lists 6/24/25 only as a Regular "
             "Board Meeting. 2.5 h. No YouTube id to confirm."),
    "CVUSD_BM_2023 11 14.mp4": dict(
        meeting_ids=["CUBSD9721B9D", "CWNNQC60A941"], role="full", confidence="low",
        note="11/14/23 had a regular meeting (5:03pm) and a workshop. The 5.3 h file may "
             "include both. Needs a look at the video."),
    "Audio_260908_1744.mp3": dict(
        role="audio-only", confidence="high",
        note="Audio recorded 9/8/26 from 5:44pm, 1.9 h. BoardDocs has no meeting after 7/23/26."),
    "CVUSD_BM_2026 0908_v1.mp4": dict(
        role="full", confidence="high",
        note="1.85 h. A second 9/8/26 video (CVUSD_BM_2026_0908.mp4) is only 1.0 h."),
    "CVUSD_BM_2026_0908.mp4": dict(
        role="alt-version", confidence="high",
        note="1.0 h, shorter than the _v1 file. Possibly a partial export."),
    # Short clips. The speaker is not assumed from the filename.
    "CVUSD_BM_20240813_jimmiller.mp4": dict(role="clip", confidence="high",
        note="12 min clip. Filename suggests a trustee report (speaker not verified)."),
    "CVUSD_BM_20260217_JM.mp4": dict(role="clip", confidence="high",
        note="8 min clip. 'JM' not verified."),
    "jmiller_boardreport_06102025.mp4": dict(role="clip", confidence="high",
        note="3 min clip. Filename suggests a trustee report (speaker not verified)."),
    "DM_09122023.mov": dict(role="clip", confidence="high",
        note="8 min clip from 9/12/23. Who 'DM' is is unknown."),
}

DATE_PATTERNS = [  # (regex, function -> (y, m, d))
    (r"GMT(\d{4})(\d{2})(\d{2})-(\d{2})", None),                 # Zoom UTC stamp: use creation time
    (r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)", lambda g: (g[0], g[1], g[2])),        # 20240611
    (r"(20\d{2})[ _](\d{2})(\d{2})(?!\d)", lambda g: (g[0], g[1], g[2])),           # 2026 0908 / 2026_0609
    (r"(20\d{2})_(\d{2})_(\d{2})", lambda g: (g[0], g[1], g[2])),                   # 2023_06_13
    (r"(20\d{2}) (\d{1,2}) (\d{1,2})(?!\d)", lambda g: (g[0], g[1], g[2])),         # 2023 3 14
    (r"(\d{1,2})\.(\d{1,2})\.(\d{2})(?!\d)", lambda g: ("20" + g[2], g[0], g[1])),  # 10.8.24
    (r"(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)", lambda g: (g[2], g[0], g[1])),        # 09122023
    (r"(?<!\d)(\d{2})(\d{2})(\d{2})_\d{4}", lambda g: ("20" + g[0], g[1], g[2])),   # 260908_1744
    (r"(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)", lambda g: ("20" + g[2], g[0], g[1])),   # 041525
]

def date_from_name(name, created_pt):
    for rx, fn in DATE_PATTERNS:
        m = re.search(rx, name)
        if not m:
            continue
        if fn is None:
            return created_pt.date() if created_pt else None
        try:
            return date(*map(int, fn(m.groups())))
        except ValueError:
            continue
    return None

def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                        "-show_entries", "format=duration:format_tags=creation_time",
                        str(path)], capture_output=True, text=True)
    fmt = json.loads(r.stdout or "{}").get("format", {})
    dur = float(fmt["duration"]) if "duration" in fmt else None
    ct = fmt.get("tags", {}).get("creation_time")
    created = (datetime.fromisoformat(ct.replace("Z", "+00:00")).astimezone(PT)
               if ct else None)
    return dur, created

def main():
    meetings = [m for m in json.loads(LIST.read_text()) if m.get("numberdate") and m.get("unique")]
    by_id = {m["unique"]: m for m in meetings}
    by_date = {}
    for m in meetings:
        by_date.setdefault(m["numberdate"], []).append(m)
    yt = json.loads(YT.read_text()) if YT.exists() else {}

    files = sorted(p for p in FOLDER.iterdir() if p.suffix.lower() in MEDIA)
    rows = []
    for p in files:
        dur, created = probe(p)
        ov = OVERRIDES.get(p.name, {})
        d = date.fromisoformat(ov["date"]) if "date" in ov else date_from_name(p.name, created)
        row = dict(file=p.name, size_gb=round(p.stat().st_size / 1e9, 2),
                   duration_s=round(dur) if dur else None,
                   duration_h=round(dur / 3600, 2) if dur else None,
                   created_pt=created.strftime("%Y-%m-%d %H:%M") if created else None,
                   file_date=d.isoformat() if d else None,
                   meeting_ids=[], role="full", part=None, confidence="low",
                   basis="", youtube_match=None, note="")

        # Candidate meetings: same date, else +/- 1 day.
        cands, basis = [], ""
        if d:
            key = d.strftime("%Y%m%d")
            cands = [m for m in by_date.get(key, []) if "Canceled" not in m["name"]]
            basis = "filename date"
            if not cands:
                for delta in (-1, 1):
                    k = (d + timedelta(days=delta)).strftime("%Y%m%d")
                    cands += [m for m in by_date.get(k, []) if "Canceled" not in m["name"]]
                basis = "filename date +/-1 day" if cands else "no BoardDocs meeting on/near date"

        # YouTube length match (within 2 s) among candidates.
        ytm = [m for m in cands if dur and m["unique"] in yt and yt[m["unique"]].get("length")
               and abs(yt[m["unique"]]["length"] - dur) <= 2]
        if ytm:
            row["youtube_match"] = yt[ytm[0]["unique"]]["video_id"]

        if "meeting_ids" in ov:
            row["meeting_ids"] = ov["meeting_ids"]
            row["basis"] = "override"
        elif ytm:
            row["meeting_ids"] = [ytm[0]["unique"]]
            row["role"], row["confidence"] = "published", "high"
            row["basis"] = basis + " + YouTube length match"
        elif len(cands) == 1:
            row["meeting_ids"] = [cands[0]["unique"]]
            row["confidence"] = "high" if basis == "filename date" else "medium"
            row["basis"] = basis
        else:
            row["meeting_ids"] = [m["unique"] for m in cands]
            row["basis"] = basis + (f" ({len(cands)} candidates)" if cands else "")
        if ytm and "meeting_ids" in ov:
            row["basis"] += " + YouTube length match"
        for k in ("role", "part", "confidence", "note"):
            if k in ov:
                row[k] = ov[k]
        if not row["meeting_ids"]:
            row["confidence"] = "no meeting"
            row["note"] = row["note"] or "No BoardDocs meeting on this date (BoardDocs has none after 7/23/26)."
        row["meetings"] = [f'{by_id[i]["numberdate"]} {by_id[i]["name"]}' for i in row["meeting_ids"]]
        rows.append(row)

    # Self-checks.
    assert len(rows) == len(files), "every file must get a row"
    for r in rows:
        for i in r["meeting_ids"]:
            assert i in by_id, f"{r['file']}: unknown meeting id {i}"

    # Primary recording per meeting: the YouTube-matched file, else a lone full recording.
    primary = {}
    for r in rows:
        if r["role"] == "published":
            primary[r["meeting_ids"][0]] = r["file"]
    for r in rows:
        if r["role"] == "full" and len(r["meeting_ids"]) == 1:
            mid = r["meeting_ids"][0]
            others = [x for x in rows if mid in x["meeting_ids"] and x is not r
                      and x["role"] in ("full", "alt-version", "raw-part", "published")]
            if mid not in primary and not others:
                primary[mid] = r["file"]
    for r in rows:
        r["primary"] = any(primary.get(i) == r["file"] for i in r["meeting_ids"])

    covered = {i for r in rows if r["role"] not in ("clip",) for i in r["meeting_ids"]}
    first = min(r["file_date"] for r in rows if r["file_date"]).replace("-", "")
    missing = [m for m in sorted(meetings, key=lambda m: m["numberdate"])
               if m["numberdate"] >= first and m["unique"] not in covered
               and "Canceled" not in m["name"]]

    OUT_JSON.write_text(json.dumps(dict(
        folder=FOLDER.name, generated=datetime.now(PT).isoformat(timespec="seconds"),
        files=rows,
        meetings_without_recording=[dict(date=m["numberdate"], id=m["unique"], name=m["name"])
                                    for m in missing]), indent=1))

    # Readable table.
    L = [f"# Recordings → BoardDocs meetings", "",
         f"Generated by `recordings.py`. {len(rows)} files in `{FOLDER.name}/`.", "",
         "| File | Length | Created (PT) | Meeting | Role | Conf. | Primary | Note |",
         "|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["file_date"] or "", r["file"])):
        mt = "<br>".join(f'{x} (`{i}`)' for x, i in zip(r["meetings"], r["meeting_ids"])) or "**none in BoardDocs**"
        role = r["role"] + (f' {r["part"]}' if r["part"] else "")
        L.append(f'| {r["file"]} | {r["duration_h"]} h | {r["created_pt"] or ""} | {mt} | {role} '
                 f'| {r["confidence"]} | {"✓" if r["primary"] else ""} | {r["note"]} |')
    L += ["", f"## BoardDocs meetings since {first[:4]}-{first[4:6]}-{first[6:]} with no recording here ({len(missing)})", ""]
    L += [f'- {m["numberdate"][:4]}-{m["numberdate"][4:6]}-{m["numberdate"][6:]} {m["name"]} (`{m["unique"]}`)'
          for m in missing]
    OUT_MD.write_text("\n".join(L) + "\n")

    from collections import Counter
    print(f"{len(rows)} files -> {OUT_JSON.relative_to(ROOT)}, {OUT_MD.relative_to(ROOT)}")
    print("roles:", dict(Counter(r["role"] for r in rows)))
    print("confidence:", dict(Counter(r["confidence"] for r in rows)))
    print("no meeting id:", [r["file"] for r in rows if not r["meeting_ids"]])
    print("multiple ids:", [r["file"] for r in rows if len(r["meeting_ids"]) > 1])
    print(f"meetings with a recording: {len({i for r in rows if r['role'] != 'clip' for i in r['meeting_ids']})}; "
          f"without (since {first}): {len(missing)}")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Minutes from Simbli (eBOARDsolutions), where CVUSD moved its board meetings after
BoardDocs. BoardDocs' last Governing Board meeting is 2026-07-23; Simbli's first is
the same 7/23/26 workshop, so Simbli is used only for meetings AFTER BoardDocs ends.

    python3 simbli.py check      # print the votes parsed from cached minutes
    python3 boarddocs.py build   # includes these meetings automatically

GETTING NEW MINUTES (by hand, in a browser). Simbli's pages are built with JavaScript
and sit behind an Imperva bot check, which blocks scripts and headless browsers
(tried Dec 2026: plain HTTP and Playwright both get "Request unsuccessful"). Do not
try to get around it. Instead, after each meeting:
  1. Open the listing (Meetings -> Meetings Listing -> Prior) in a normal browser:
     https://simbli.eboardsolutions.com/SB_Meetings/SB_MeetingListing.aspx?S=36031467
     Skip Personnel Commission meetings (joint workshops with the Board are kept).
  2. Open the meeting's minutes: .../ViewMeeting.aspx?S=36031467&MID=<mid>&T=1
     (the MID is in the meeting link). Wait until the minutes reach "Adjournment".
  3. Run CAPTURE_JS (below) in that page. It returns the minutes as simple HTML: one
     <p> per line, YouTube links kept on their lines (per-item video times).
     Save it as data/minutes_simbli/YYYYMMDD_<mid>.html.
  4. Add the meeting to data/simbli_meetings.json; then build, analyze, remarks.
In a Claude session this is done with the in-app browser (see CLAUDE.md).

Simbli's vote format, rewritten into the BoardDocs widget form before parsing so all of
boarddocs.py's rules apply unchanged (simbli_lines):
    Motion made by: X / Motion seconded by: Y  -> Motion by X, second by Y.
    Voting results: Unanimously approved       -> Final Resolution: Motion Carries (dropped if blank)
    Yes: A, B, C   /  No: D                    -> Aye: A, B, C  /  No: D
    Voting Members / "X, Board Member - Absent"-> Members present: (everyone not absent)
    "J. Miller" (mid-line initials)            -> "Miller" (names are matched by surname)
    "Trustee X made a motion to ..."           -> "Trustee X motioned to ..."
    "Consensus of the Board ..." + Aye/No      -> result "Consensus of the Board (no formal motion)"
label_procedural adds "Motion to remove/reject/deny/table: ..." when the vote was on such
a motion, so a failed motion to remove items never reads as the item itself failing.
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).parent
SITE = "36031467"
BASE = "https://simbli.eboardsolutions.com"
LISTING = f"{BASE}/SB_Meetings/SB_MeetingListing.aspx?S={SITE}"
LISTFILE = ROOT / "data" / "simbli_meetings.json"
CACHE = ROOT / "data" / "minutes_simbli"

# Run in a Simbli minutes page (browser console or the in-app browser).
CAPTURE_JS = r"""
(() => { const s = document.querySelector('section#meetingMinutes');
  const as = [...s.querySelectorAll('a[href*="youtu"]')], saved = as.map(a => a.innerHTML);
  as.forEach(a => { const u = a.href.replace(/^http:\/\/https\/\//, 'https://').replace(/[?&]si=[^&]*/, '')
                                .replace(/youtu\.be\/([^&?]+)&/, 'youtu.be/$1?');
                    a.insertAdjacentText('beforeend', ' ⟦' + u + '⟧'); });
  const txt = s.innerText; as.forEach((a, i) => a.innerHTML = saved[i]);
  const esc = x => x.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return txt.split('\n').map(x => x.replace(/[​ ]/g, ' ').replace(/\s+/g, ' ').trim()).filter(Boolean)
    .map(l => { const m = l.match(/^(.*?)\s*⟦([^⟧]+)⟧(.*)$/);
      return m ? `<p><a href="${esc(m[2])}">${esc((m[1] + ' ' + m[3]).trim() || 'Video')}</a></p>` : `<p>${esc(l)}</p>`; })
    .join('\n'); })()
"""


def minutes_url(mid):
    return f"{BASE}/SB_Meetings/ViewMeeting.aspx?S={SITE}&MID={mid}&T=1"


def cache_path(m):
    return CACHE / f"{m['date'].replace('-', '')}_{m['mid']}.html"


# ------------------------------------------------------------------ parse ----
RESULT_MAP = [(re.compile(r"unanimous|approved|carrie[sd]|passe[sd]|adopted", re.I), "Motion Carries"),
              (re.compile(r"fail|denied|defeated|not approved", re.I), "Motion Fails")]


def simbli_lines(lines):
    """Rewrite Simbli's labels into the forms boarddocs.parse_meeting_lines reads."""
    lines = [dict(l, text=INITIAL_RE.sub("", l["text"])) for l in lines]   # "L. Schworm" -> "Schworm"
    out, i = [], 0
    while i < len(lines):
        l = dict(lines[i]); t = l["text"]
        if re.match(r"^Voting Members$", t, re.I):          # attendance block
            present, j = [], i + 1
            while j < len(lines) and re.search(r",\s*(Governing Board|Board Member|Student)", lines[j]["text"]):
                nm = lines[j]["text"].split(",")[0].strip()
                if not re.search(r"-\s*Absent\b", lines[j]["text"], re.I):
                    present.append(nm)
                j += 1
            out.append({**l, "text": "Members present: " + ", ".join(present)})
            out += lines[i + 1:j]
            i = j; continue
        m = re.match(r"^Motion made by:\s*(.+)$", t, re.I)
        if m:                                   # merge with the "seconded by" line after it
            l["text"] = "Motion by " + m[1].strip()
            if i + 1 < len(lines):
                m2 = re.match(r"^Motion seconded by:\s*(.+)$", lines[i + 1]["text"], re.I)
                if m2:
                    l["text"] += ", second by " + m2[1].strip()
                    i += 1
            l["text"] += "."
            out.append(l); i += 1; continue
        m = re.match(r"^Motion seconded by:\s*(.+)$", t, re.I)
        if m:
            l["text"] = "Second by " + m[1].strip() + "."
        m = re.match(r"^Voting results:\s*(.*)$", t, re.I)
        if m:
            raw = m[1].strip()
            if not raw:
                i += 1; continue                    # blank: the result comes from the counts
            res = next((v for rx, v in RESULT_MAP if rx.search(raw)), raw)
            l["text"] = "Final Resolution: " + res
        m = re.match(r"^Yes:\s*(.*)$", t, re.I)
        if m:
            l["text"] = "Aye: " + m[1]
        # a motion statement written as a sentence: end it, so a seconder never runs on
        if re.match(r"^Motion by\b", l["text"], re.I) and not re.search(r"[.!?]$", l["text"]):
            l["text"] += "."
        l["text"] = re.sub(r"\bmade a motion to\b", "motioned to", l["text"])
        out.append(l)
        if re.match(r"^Consensus of the Board\b", t, re.I):     # an informal show of hands
            out.append({**l, "text": "Final Resolution: Consensus of the Board (no formal motion)"})
        i += 1
    return out


INITIAL_RE = re.compile(r"(?<=[\s,:])[A-Z]\.\s+(?=[A-Z][a-z])")   # mid-line only: "A. Approve:" headings keep their letter
# motions that are not the item itself; without a label, "Motion Fails" under
# "Approve: Travel and Conference" would read as if the item failed
PROC_RE = re.compile(r"\bmotion(?:ed)?\b[^.]{0,80}?\bto\s+(table|remove|reject|deny|amend|postpone|reconsider)\b", re.I)


def label_procedural(lines, v):
    if v["result"].lower().startswith("motion to") or "Consensus" in v["result"]:
        return
    end = next((k for k in range(v["_line"], v["_end"] + 1) if B_ROLL.match(lines[k]["text"])), v["_line"])
    for k in range(end - 1, max(-1, v["_line"] - 5), -1):
        m = PROC_RE.search(lines[k]["text"])
        if m:
            v["result"] = f"Motion to {m[1].lower()}: {v['result']}"
            return


def parsed_meetings():
    """Meetings in the shape boarddocs.build() collects (raw votes, present list)."""
    import boarddocs as B
    global B_ROLL
    B_ROLL = B.ROLL_LABEL
    if not LISTFILE.exists():
        return []
    out = []
    for m in json.loads(LISTFILE.read_text())["meetings"]:
        p = cache_path(m)
        if not p.exists():
            continue
        lines, video = B.html_to_lines(p.read_text())
        lines = simbli_lines(lines)
        votes = B.parse_meeting_lines(lines, keep_pos=True)
        for v in votes:
            label_procedural(lines, v)
            for k in ("_line", "_end", "_fmt"):
                v.pop(k, None)
        out.append({"date": m["date"], "name": m["name"], "unique": f"simbli-{m['mid']}",
                    "minutes_url": minutes_url(m["mid"]), "video": video,
                    "present_raw": B.members_present(lines), "raw_votes": votes})
    return out


def check():
    for m in parsed_meetings():
        print(f"\n== {m['date']} {m['name']}  video={m['video']}  present={m['present_raw']}")
        for v in m["raw_votes"]:
            print(f"  {v['item'][:70]!r}  t={v['t']}\n     {v['motion_by_raw']} / {v['second_by_raw']} -> {v['result']}"
                  f"  Aye {v['aye_raw']}  Nay {v['nay_raw']}  Abs {v['abstain_raw']}  Absent {v['absent_raw']}")


if __name__ == "__main__":
    check()

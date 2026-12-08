#!/usr/bin/env python3
"""
Backfill the full Cajon Valley USD trustee voting record straight from BoardDocs.

BoardDocs exposes an undocumented-but-stable JSON/HTML API behind the public
site.  We use two endpoints:

  POST Board.nsf/BD-GetMeetingsList?open   body: current_committee_id=<cid>
       -> JSON list of every meeting (unique id + date + name)
  POST Board.nsf/BD-GetMinutes?open        body: id=<mid>&current_committee_id=<cid>
       -> HTML of that meeting's approved minutes (votes + timestamped video links)

Usage:
  python3 boarddocs.py              # fetch any missing minutes, then build data
  python3 boarddocs.py fetch        # only download (cache) minutes HTML
  python3 boarddocs.py build        # only parse cached HTML -> docs/data.js
  python3 boarddocs.py list         # refresh the meetings list

Cached files live in data/minutes/ so re-runs are cheap and resumable.
"""
import html as htmllib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).parent
CACHE = ROOT / "data" / "minutes"
LISTFILE = ROOT / "data" / "meetings_list.json"
OUT = ROOT / "docs" / "data.json"

BASE = "https://go.boarddocs.com/ca/cvusd/Board.nsf"
COMMITTEE_ID = "AB99H22302FF"          # Governing Board (regular meetings + workshops)
DISTRICT = "Cajon Valley Union School District"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")
DELAY = 0.4                            # seconds between requests (be polite)

# Known current-board spellings so variants collapse to one canonical name.
KNOWN_ALIASES = {
    "James Miller":      ["james miller", "jim miller"],
    "Karen Clark-Mejia": ["karen clark-mejia", "karen clark mejia"],
    "Anthony Carnevale": ["anthony carnevale", "tony carnevale"],
    "Jolyana Jirjees":   ["jolyana jirjees"],
    "Lily Schworm":      ["lily schworm"],
}

# ----------------------------------------------------------------- network ---
def _post(endpoint, data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(BASE + "/" + endpoint + "?open", data=body, headers={
        "User-Agent": UA,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": BASE + "/vpublic?open",
    })
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "replace")

def get_meetings_list(force=False):
    if LISTFILE.exists() and not force:
        return [m for m in json.loads(LISTFILE.read_text()) if m.get("numberdate") and m.get("unique")]
    raw = _post("BD-GetMeetingsList", {"current_committee_id": COMMITTEE_ID})
    meetings = [m for m in json.loads(raw) if m.get("numberdate") and m.get("unique")]
    LISTFILE.parent.mkdir(parents=True, exist_ok=True)
    LISTFILE.write_text(json.dumps(meetings, indent=2))
    print(f"meetings list: {len(meetings)} meetings")
    return meetings

def cache_path(m):
    return CACHE / f"{m['numberdate']}_{m['unique']}.html"

def fetch_all(meetings):
    CACHE.mkdir(parents=True, exist_ok=True)
    todo = [m for m in meetings if not cache_path(m).exists()]
    print(f"{len(meetings) - len(todo)} cached, {len(todo)} to download")
    for i, m in enumerate(todo, 1):
        try:
            html = _post("BD-GetMinutes", {"id": m["unique"], "current_committee_id": COMMITTEE_ID})
        except Exception as e:
            print(f"  ! {m['numberdate']} {m['unique']}: {e}")
            continue
        cache_path(m).write_text(html)
        if i % 20 == 0 or i == len(todo):
            print(f"  fetched {i}/{len(todo)}")
        time.sleep(DELAY)

# -------------------------------------------------------------- html->lines --
BLOCK = {"p", "dt", "dd", "li", "tr", "div", "h1", "h2", "h3", "br"}

class MinutesParser(HTMLParser):
    """Flatten minutes HTML into lines, tagging each line with a video timestamp
    if it sits inside a timestamped YouTube link."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = []
        self.buf = []
        self.cur_uri = None
        self.cur_t = None
        self.main_video = None

    def _flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if text:
            self.lines.append({"text": text, "uri": self.cur_uri, "t": self.cur_t})
        self.buf = []
        self.cur_uri = None
        self.cur_t = None

    def handle_starttag(self, tag, attrs):
        if tag in BLOCK:
            self._flush()
        if tag == "a":
            href = htmllib.unescape(dict(attrs).get("href", "") or "")
            if "youtu" in href:
                if self.main_video is None:
                    self.main_video = video_base(href)
                mt = re.search(r"[?&]t=(\d+)", href)
                if mt:
                    self.cur_uri = href
                    self.cur_t = int(mt.group(1))

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self._flush()

    def handle_data(self, data):
        self.buf.append(data)

def html_to_lines(html):
    p = MinutesParser()
    p.feed(html)
    p._flush()
    return p.lines, p.main_video

def video_base(uri):
    if not uri:
        return None
    uri = htmllib.unescape(uri)
    uri = re.sub(r"[?&]si=[^&]*", "", uri)
    uri = re.split(r"[?&]t=", uri)[0]
    return uri.rstrip("?&")

# ------------------------------------------------------------------ names ----
def clean_name(s):
    s = re.sub(r"\s+", " ", s).strip().strip(".,;:")
    return s

def surname_key(name):
    toks = clean_name(name).split()
    if not toks:
        return ""
    return re.sub(r"[^a-z\-]", "", toks[-1].lower())

def split_names(blob):
    blob = re.sub(r"\band\b", ",", blob, flags=re.I).replace("&", ",")
    out = []
    for chunk in blob.split(","):
        c = clean_name(chunk)
        # drop titles / non-name noise
        if not c or len(c) < 3 or not re.search(r"[A-Za-z]", c):
            continue
        if re.search(r"\b(motion|second|resolution|carries|fails|none|absent|present)\b", c, re.I):
            continue
        out.append(c)
    return out

# ------------------------------------------------------------------ votes ----
HEAD_RE = re.compile(r"^\s*(\d+|[A-Z])\.\s+\S")
MOTION_RE = re.compile(r"\b(?:motion by|moved by)\b", re.I)
# a colon-list roll line: Aye:/Ayes:/Nay:/No:/Noe:/Noes:/Abstain:/Absent:/Recused:
ROLL_LABEL = re.compile(r"^\s*(?:Ayes?|Nays?|No(?:es?)?|Abstain(?:ed)?|Absent|Recused?|"
                        r"Not\s+Present(?:\s+at\s+Vote)?)\s*:", re.I)
# a vote result that no "Motion by" line introduced (worded "Motion to table by ...",
# "Trustee X motioned ...", or called in transcript text): start a block here
RESULT_START = re.compile(r"^\s*(?:Final\s+Resolution\s*:|(?:Ayes?|Nays?|No(?:es?)?)\s*:)", re.I)
# one name per line, as in a roll line written vertically ("Aye:" / "Jo Alegria" / ...)
NAME_LINE = re.compile(r"^\s*[A-Z][A-Za-z.'’\-]+(?:\s+[A-Z][A-Za-z.'’\-]+){1,2}\s*$")
MOTION_TO_RE = re.compile(
    r"\b[Mm]otion\s+to\s+.{0,100}?\bby\s+(?:Trustee\s+)?([A-Z][\w'’\-]+(?:\s+[A-Z][\w'’\-]+)?)")
SECOND_RE = re.compile(
    r"\b(?:second(?:ed)? by)\s+(.+?)"
    r"(?:[.,;]|\s+(?:with|to\b|and\s+second|Final|Aye|Nay|Abstain|Absent)|$)", re.I)

# --- Format B: oral "Roll Call Vote" blocks, one member per line ------------
# e.g.  "Roll Call Vote:" / "Miller - Nay" / "Clark-Mejia – Aye" / "Motion passes 4-1"
DASHVOTE = re.compile(
    r"^\s*([A-Z][A-Za-z.'’\-]+(?:\s+[A-Z][A-Za-z.'’\-]+)?)"
    r"\s*[-–—]\s*"
    r"(Ayes?|Yes|Nays?|Noe|No|Abstain(?:ed)?|Absent|Recuse[d]?|Not\s+Present(?:\s+at\s+Vote)?)\s*$",
    re.I)
TALLY_RE = re.compile(r"\bMotion\s+(passes|carries|carried|fails|failed)\s*(\d+)\s*[-–]\s*(\d+)", re.I)
MOTIONED_RE = re.compile(r"\b(?:Trustee\s+)?([A-Z][\w.'’\-]+(?:\s+[A-Z][\w.'’\-]+)?)\s+motioned\b")
SECONDED_RE = re.compile(r"\b(?:Trustee\s+)?([A-Z][\w.'’\-]+(?:\s+[A-Z][\w.'’\-]+)?)\s+seconded\b")

def norm_vote(v):
    v = v.strip().lower()
    if v.startswith(("aye", "yes", "ay ")):
        return "Aye"
    if v in ("no", "noe") or v.startswith("nay") or v == "nays":
        return "Nay"
    if v.startswith(("absta", "recus")):
        return "Abstain"
    if v.startswith("absent") or "not present" in v:
        return "Absent"
    return None

def find_mover_seconder(lines, start, window=12):
    """Scan backward from a roll-call block for who moved / seconded it."""
    mover = second = None
    for k in range(start - 1, max(-1, start - window), -1):
        t = lines[k]["text"]
        if not mover:
            m = MOTION_RE.search(t)
            if m:
                mm = re.search(r"(?:motion by|moved by)\s+([^.,;]+?)(?:,|\s+second|\s+and\b|$)", t, re.I)
                if mm:
                    mover = clean_name(mm.group(1))
            else:
                mm = MOTIONED_RE.search(t)
                if mm:
                    mover = clean_name(mm.group(1))
        if not second:
            sv = SECOND_RE.search(t) or SECONDED_RE.search(t)
            if sv:
                second = clean_name(sv.group(1))
        if mover and second:
            break
    return mover, second

def build_rollcall_vote(members, tally, section, sub, link, mover, second):
    aye = [nm for nm, val in members if val == "Aye"]
    nay = [nm for nm, val in members if val == "Nay"]
    abstain = [nm for nm, val in members if val == "Abstain"]
    absent = [nm for nm, val in members if val == "Absent"]
    if not (aye or nay or abstain):
        return None
    if tally:
        verb, y, n = tally
        result = ("Motion Carries" if verb.lower().startswith(("pass", "carr")) else "Motion Fails")
        result += f" ({y}-{n})"
    else:
        result = "Motion Carries" if len(aye) > len(nay) else "Motion Fails"
    item = re.sub(r"\s+", " ", (sub or section or "Agenda item")).strip()
    return {
        "section": re.sub(r"\s+", " ", section).strip(), "item": item,
        "motion_by_raw": mover, "second_by_raw": second, "result": result,
        "aye_raw": aye, "nay_raw": nay, "abstain_raw": abstain, "absent_raw": absent,
        "video": video_base(link[0]) if link else None, "t": link[1] if link else None,
    }

def roll_line(lines, k):
    """Return (text, next index) for a colon roll line. If its list is empty, the
    names follow one per line ("Aye:" / "Jo Alegria" / "James Miller"); join them."""
    t = lines[k]["text"]
    k += 1
    if re.match(r"^[^:]*:\s*$", t):
        names = []
        while (k < len(lines) and NAME_LINE.match(lines[k]["text"])
               and not ROLL_LABEL.match(lines[k]["text"])):
            names.append(lines[k]["text"].strip()); k += 1
        t = t.rstrip() + " " + ", ".join(names)
    return t, k

def mover_before(lines, i, window=4):
    """Mover and seconder from the few lines just above a vote result that had no
    "Motion by" line. Stops at a heading or another vote so it never borrows them."""
    mover = second = None
    for k in range(i - 1, max(-1, i - 1 - window), -1):
        t = lines[k]["text"]
        if (HEAD_RE.match(t) or ROLL_LABEL.match(t) or DASHVOTE.match(t)
                or re.match(r"final\s+resolution", t, re.I)):
            break
        if not mover:
            mm = (re.search(r"(?:motion by|moved by)\s+(?:Trustee\s+)?([^.,;]+?)(?:,|\s+second|\s+and\b|\s+to\b|$)", t, re.I)
                  or MOTION_TO_RE.search(t) or MOTIONED_RE.search(t))
            if mm:
                mover = clean_name(mm.group(1))
        if not second:
            sv = SECOND_RE.search(t) or SECONDED_RE.search(t)
            if sv:
                second = clean_name(sv.group(1))
    return mover, second

MOTION_PHRASE_RE = re.compile(
    r"\b[Mm]otion(?:ed)?(?:\s+by\s+(?:Trustee\s+)?[A-Z][\w'’\-]+(?:\s+[A-Z][\w'’\-]+)?)?\s+"
    r"(to\s+(?:table|extend|adjourn|recess|reconsider|amend|postpone|continue|remove)\b[^,.;]{0,60}?)"
    r"(?=\s+by\b|\s*[,.;]|\s+second|\s+and\b|$)")

# "Motion by X, second by Y to table Item 16": the purpose after the second
TRAILING_TO_RE = re.compile(
    r"\bsecond(?:ed)?\s+by\s+(?:Trustee\s+)?[A-Z][\w'’\-]+(?:\s+[A-Z][\w'’\-]+)?\s+"
    r"(to\s+(?:table|extend|adjourn|recess|reconsider|amend|postpone|continue|remove)\b[^,.;]{0,60}?)(?=\s*[,.;]|$)")

def motion_phrase(lines, i, window=3, include_self=True):
    """'to table', 'to extend the meeting by 15 mins', ... for the vote whose motion
    is at (or just above) line i. Only procedural motions: for those, "Motion
    Carries" alone would read as if the item itself was approved.
    The NEAREST motion statement decides; a motion that died (no second) is skipped
    over only if it is not the nearest; a plain "Motion by X, second by Y" line may
    be described by the line just above it ("Trustee X motioned to table ...")."""
    def is_motion(t):
        return bool(MOTION_RE.search(t) or MOTION_TO_RE.search(t) or MOTIONED_RE.search(t)
                    or re.search(r"\bmotion(?:ed)?\s+to\b", t, re.I))
    dead = re.compile(r"\b(?:dies|died|no\s+second|without\s+a\s+second|withdr\w*|does\s+not\s+pass|"
                      r"passes|passed|fails|failed)\b", re.I)
    k = i
    if include_self and k >= 0:
        t = lines[k]["text"]
        m = MOTION_PHRASE_RE.search(t) or TRAILING_TO_RE.search(t)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
        if is_motion(t) and re.search(r"\bto\s+\w", re.split(r"second", t, flags=re.I)[0]):
            return None          # the motion line says what it was, and it is not procedural
        k -= 1
    for q in range(k, max(-1, k - window), -1):
        t = lines[q]["text"]
        if HEAD_RE.match(t) or ROLL_LABEL.match(t) or DASHVOTE.match(t):
            break
        if re.match(r"\s*final\s+resolution", t, re.I) and not is_motion(t):
            break
        if not is_motion(t):
            continue
        if dead.search(t):
            return None
        m = MOTION_PHRASE_RE.search(t)
        return re.sub(r"\s+", " ", m.group(1)).strip() if m else None
    return None

def roll_call_follows(lines, j):
    """True if a "Roll Call Vote" header at j is followed by "Surname - Vote" lines."""
    return any(j + d < len(lines) and DASHVOTE.match(lines[j + d]["text"]) for d in (1, 2))

def parse_meeting_lines(lines, keep_pos=False):
    """Return list of raw vote dicts (names still un-normalized).
    keep_pos=True keeps each vote's line span (_line, _end) for remarks.py."""
    votes = []
    cur_section = ""
    cur_sub = ""
    cur_title = ""        # best specific item title seen since the section heading
    cur_desc = ""         # the item's recommendation text ("It is recommended …")
    cur_link = None
    last_title = ""       # the most recent item title since the last vote
    last_action = ""      # the most recent action-style title ("Approve: …"), any length
    pending = None        # a motion whose result comes later (transcript discussion between)
    n = len(lines)
    i = 0
    while i < n:
        l = lines[i]
        txt = l["text"]
        if l.get("t"):
            cur_link = (l["uri"], l["t"])
        hm = HEAD_RE.match(txt)
        if hm:
            if hm.group(1).isdigit():
                cur_section, cur_sub, cur_title, cur_desc = txt, "", "", ""
            else:
                cur_sub = txt
                cur_title = txt
                cur_desc = ""
        elif not cur_title and is_title_like(txt):
            cur_title = txt
            cur_desc = ""
        if not hm and is_title_like(txt):
            last_title = txt
        if hm:
            pending = None
        if (not hm and 4 <= len(txt) <= 220 and _ACTION.match(txt)
                and not _BOILER.match(txt) and not _NO_VOTE.match(txt)):
            last_action = txt
        elif not cur_desc and re.match(r"it is recommended", txt, re.I):
            cur_desc = txt

        # Format B: a run of "Surname - Vote" lines (an oral roll-call vote).
        next_is_vote = i + 1 < n and DASHVOTE.match(lines[i + 1]["text"])
        prev_is_header = i > 0 and re.match(r"roll\s*call", lines[i - 1]["text"], re.I)
        if DASHVOTE.match(txt) and (next_is_vote or prev_is_header):
            members = []
            j = i
            while j < n and DASHVOTE.match(lines[j]["text"]):
                g = DASHVOTE.match(lines[j]["text"])
                val = norm_vote(g.group(2))
                if val:
                    members.append((clean_name(g.group(1)), val))
                j += 1
            tally = None
            if j < n:
                tm = TALLY_RE.search(lines[j]["text"])
                if tm:
                    tally = (tm.group(1), tm.group(2), tm.group(3)); j += 1
            mover, second = find_mover_seconder(lines, i)
            # a descriptive "Roll Call Vote to appoint X…" header makes the best
            # item label (multiple election rounds share one section heading).
            hdr = re.match(r"roll\s*call\s*vote\s*(?:to\s+)?(.{4,90}?)[.:]?\s*$",
                           lines[i - 1]["text"], re.I) if i else None
            item_label = ("Roll call: " + hdr.group(1).strip()) if hdr and hdr.group(1) else (cur_sub or cur_title)
            v = build_rollcall_vote(members, tally, cur_section, item_label,
                                    cur_link, mover, second)
            if v:
                v["desc"] = cur_desc
                # a roll call supersedes an ADJACENT widget block for the same item
                # (the widget lists only Ayes); but never another roll call, since
                # consecutive roll calls are separate rounds of the same election.
                # A new motion line in between means a separate vote (e.g. "Voting
                # to approve 12:O:19" / "Motion by ..." after the main consent vote).
                between = [lines[q]["text"] for q in range(votes[-1].get("_end", i), i)] if votes else []
                new_motion = any(MOTION_RE.search(t) or MOTIONED_RE.search(t) or MOTION_TO_RE.search(t)
                                 for t in between)
                if (votes and votes[-1].get("_fmt") == "A"
                        and votes[-1].get("_line", -99) >= i - 6
                        and votes[-1]["item"] == v["item"] and not new_motion):
                    votes.pop()
                ph = motion_phrase(lines, i - 1, window=4, include_self=False)
                if ph:
                    v["result"] = f"Motion {ph}: {v['result']}"
                v["_line"] = i; v["_fmt"] = "B"; v["_end"] = max(j, i + 1)
                votes.append(v)
                pending = None
            cur_title = ""; cur_desc = ""; last_title = ""; last_action = ""   # next item supplies its own
            i = max(j, i + 1)
            continue

        result_start = bool(RESULT_START.match(txt))
        if MOTION_RE.search(txt) or result_start:
            if result_start and ROLL_LABEL.match(txt):
                # a bare roll list ("Second by X." / "Aye: ..."): read the labels here
                block, k = [], i
                while k < n and ROLL_LABEL.match(lines[k]["text"]):
                    t, k = roll_line(lines, k); block.append(t)
                j = k
            else:
                block = [txt]
                j = i + 1
                while j < n and j < i + 8:
                    t2 = lines[j]["text"]
                    # a roll-call vote follows this motion — stop and let Format B take it
                    if DASHVOTE.match(t2) or (re.match(r"roll\s*call", t2, re.I) and roll_call_follows(lines, j)):
                        break
                    if ROLL_LABEL.match(t2):
                        k = j
                        while k < n and ROLL_LABEL.match(lines[k]["text"]):
                            t, k = roll_line(lines, k); block.append(t)
                        j = k
                        break
                    block.append(t2)
                    if HEAD_RE.match(t2) or MOTION_RE.search(t2):
                        break
                    j += 1
            # a result with no motion line usually closes a list of consent sub-items
            # ("Gifts…", "Personnel…", "Travel and Conference" / speakers / vote):
            # the last title before it names the item, not the first
            if result_start and pending and not (last_action or last_title):
                label = pending["label"]
            elif result_start:
                label = last_action or last_title or cur_sub or cur_title
            elif not cur_sub and cur_title and not _ACTION.match(cur_title) and last_action:
                # e.g. "Overview: LCAP" (information, no vote) then "Second Reading/
                # Adopt: Bylaw 9320" and its motion: the action title names the vote
                label = last_action
            else:
                label = cur_sub or cur_title
            v = build_raw_vote(block, cur_section, label, cur_link)
            if v:
                if result_start:
                    mover, second = mover_before(lines, i)
                    if not (mover or second) and pending:
                        mover, second = pending["mover"], pending["second"]
                    v["motion_by_raw"] = v["motion_by_raw"] or mover
                    v["second_by_raw"] = v["second_by_raw"] or second
                pending = None
                # the motion line itself (or, for a result with no "Motion by", the
                # few lines above it) — never a request on an earlier line
                ph = (motion_phrase(lines, i - 1, window=4, include_self=False) if result_start
                      else motion_phrase(lines, i, window=2))
                if ph and not v["result"].lower().startswith("motion " + ph.split()[0]):
                    v["result"] = f"Motion {ph}: {v['result']}"
                v["desc"] = cur_desc
                v["_line"] = i; v["_fmt"] = "A"; v["_end"] = max(j, i + 1)
                votes.append(v)
            if not v and not result_start:
                # a motion with no result nearby: its result may follow a long
                # discussion; remember it until the next heading
                pm, ps = mover_before(lines, i + 1, window=1)
                pending = {"label": label, "mover": pm, "second": ps}
            if v or not result_start:
                cur_title = ""; cur_desc = ""; last_title = ""; last_action = ""   # this item was acted on
            i = max(j, i + 1) if (v or not result_start) else i + 1
            continue
        i += 1
    if not keep_pos:
        for v in votes:
            v.pop("_line", None); v.pop("_fmt", None); v.pop("_end", None)
    return votes

_BOILER = re.compile(r"^(it is recommended|speaker card|after discussion|present:|"
                     r"members? present|motion by|moved by|final resolution|aye|nay|abstain|absent|"
                     r"opened|closed|recommended|background|fiscal impact|votes\s*:|roll\s*call|"
                     r"not present|voting|the governing board|the board|dr\.|president |trustee )", re.I)

# Agenda-action labels that legitimately start a title (verb form or "Label:").
_ACTION = re.compile(r"^(approve|adopt|award|accept|authorize|appoint|ratif(?:y|ication)|receive|"
                     r"declare|resolution|public hearing|consider|discuss|revise|reject|renew(?:al)?|"
                     r"first reading|second reading|presentation|recognition|amend|elect|"
                     r"student|expulsion|readmission|nominate|hold|conduct)", re.I)

# action-style titles that are never voted on
_NO_VOTE = re.compile(r"^(presentation|recognition|discuss)", re.I)

def is_title_like(txt):
    """A plain agenda-item title line that lacks a letter prefix."""
    if len(txt) < 4 or len(txt) > 110:
        return False
    if not txt[0].isalpha() or _BOILER.match(txt):
        return False
    if _ACTION.match(txt):
        return True
    # otherwise accept a short "Label: ..." head (<=3 words before the colon)
    head = txt.split(":", 1)
    return len(head) == 2 and 1 <= len(head[0].split()) <= 3 and head[0][0].isupper()

def build_raw_vote(block, section, sub, link):
    text = " ".join(block)
    mv = re.search(r"(?:motion by|moved by)\s+([^.,;]+?)(?:,|\s+second|\s+and\s+second|\s+to\s|$)", text, re.I)
    motion_by = clean_name(mv.group(1)) if mv else None
    sv = SECOND_RE.search(text)
    second_by = clean_name(sv.group(1)) if sv else None
    # a vote's roll is given as colon lists. The board records "No" votes as
    # "Noes:" (its main dissent format), sometimes "No:"/"Noe:"/"Nay:"; "Aye:" for yes.
    NO = r"No(?:es?)?|Nays?"          # No, Noe, Noes, Nay, Nays
    NEXT = rf"(?:\s+(?:Ayes?|{NO}|Abstain(?:ed)?|Absent|Recused?|Not\s+Present(?:\s+at\s+Vote)?)\s*:|$)"
    fr = re.search(rf"Final Resolution:\s*([^\n]+?){NEXT}", text, re.I)
    result = re.sub(r"\s*Roll\s*Call\s*Vote:?\s*$", "", fr.group(1).strip(), flags=re.I) if fr else None

    def tally(label):
        m = re.search(rf"\b(?:{label})\s*:\s*(.+?){NEXT}", text, re.I)
        return split_names(m.group(1)) if m else []

    aye = tally(r"Ayes?")
    nay = tally(NO)
    abstain = tally(r"Abstain(?:ed)?")
    absent = tally(r"Absent|Not\s+Present(?:\s+at\s+Vote)?")
    if not (aye or nay or abstain):
        return None
    if not result:
        result = "Motion Carries" if len(aye) > len(nay) else "Motion Fails"
    item = re.sub(r"\s+", " ", (sub or section or "Agenda item")).strip()
    return {
        "section": re.sub(r"\s+", " ", section).strip(),
        "item": item,
        "motion_by_raw": motion_by,
        "second_by_raw": second_by,
        "result": result,
        "aye_raw": aye, "nay_raw": nay, "abstain_raw": abstain, "absent_raw": absent,
        "video": video_base(link[0]) if link else None,
        "t": link[1] if link else None,
    }

def members_present(lines):
    for i, l in enumerate(lines):
        if re.match(r"members? present", l["text"], re.I):
            tail = re.split(r"present", l["text"], flags=re.I)[1]
            names = split_names(tail)
            j = i + 1
            while len(names) < 3 and j < min(i + 3, len(lines)):
                names += [n for n in split_names(lines[j]["text"]) if n not in names]
                j += 1
            return names
    return []

# --------------------------------------------------------------- assemble ----
def build_roster(all_raw_names):
    """Cluster every raw name by surname; pick a canonical display per cluster."""
    clusters = defaultdict(Counter)
    for raw in all_raw_names:
        clusters[surname_key(raw)][clean_name(raw)] += 1
    canon = {}          # raw clean name -> canonical
    display = {}        # surname key -> canonical display
    for key, spellings in clusters.items():
        if not key:
            continue
        # prefer a known current-trustee name if any alias matches this cluster
        chosen = None
        for name, aliases in KNOWN_ALIASES.items():
            if surname_key(name) == key or any(surname_key(a) == key for a in aliases):
                chosen = name; break
        if not chosen:
            chosen = spellings.most_common(1)[0][0]   # most frequent spelling
        display[key] = chosen
        for spelling in spellings:
            canon[spelling] = chosen
    return canon, display

def build():
    meetings_meta = get_meetings_list()
    parsed = []
    all_names = []
    for m in sorted(meetings_meta, key=lambda z: z["numberdate"]):
        p = cache_path(m)
        if not p.exists():
            continue
        lines, video = html_to_lines(p.read_text())
        raw_votes = parse_meeting_lines(lines)
        present = members_present(lines)
        d = m["numberdate"]
        iso = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
        parsed.append({"date": iso, "name": m.get("name", ""), "unique": m["unique"],
                       "video": video, "present_raw": present, "raw_votes": raw_votes})
        all_names += present
        for v in raw_votes:
            all_names += v["aye_raw"] + v["nay_raw"] + v["abstain_raw"] + v["absent_raw"]
            all_names += [x for x in (v["motion_by_raw"], v["second_by_raw"]) if x]

    # Meetings after BoardDocs ended (7/23/26) come from Simbli (simbli.py)
    import simbli
    for pm in simbli.parsed_meetings():
        parsed.append(pm)
        all_names += pm["present_raw"]
        for v in pm["raw_votes"]:
            all_names += v["aye_raw"] + v["nay_raw"] + v["abstain_raw"] + v["absent_raw"]
            all_names += [x for x in (v["motion_by_raw"], v["second_by_raw"]) if x]

    canon, display = build_roster(all_names)
    def C(nm):
        if not nm:
            return None
        return canon.get(clean_name(nm)) or display.get(surname_key(nm))

    meetings = []
    for pm in parsed:
        present = []
        for nm in pm["present_raw"]:
            c = C(nm)
            if c and c not in present:
                present.append(c)
        votes = []
        for v in pm["raw_votes"]:
            aye = [C(x) for x in v["aye_raw"]]
            nay = [C(x) for x in v["nay_raw"]]
            abstain = [C(x) for x in v["abstain_raw"]]
            absent = [C(x) for x in v["absent_raw"]]
            roster = present or sorted(set(filter(None, aye + nay + abstain + absent)))
            per = {}
            for name in roster:
                if name in aye: per[name] = "Aye"
                elif name in nay: per[name] = "Nay"
                elif name in abstain: per[name] = "Abstain"
                elif name in absent: per[name] = "Absent"
                else: per[name] = "—"
            cast = set(val for val in per.values() if val in ("Aye", "Nay", "Abstain"))
            votes.append({
                "section": v["section"], "item": v["item"],
                "motion_by": C(v["motion_by_raw"]), "second_by": C(v["second_by_raw"]),
                "result": v["result"], "desc": v.get("desc", ""),
                "unanimous": len(cast) <= 1,
                "split": len(cast) > 1,
                "video": v["video"], "t": v["t"], "votes": per,
            })
        meetings.append({"date": pm["date"], "name": pm["name"], "video": pm["video"],
                         "id": pm["unique"],
                         "minutes_url": pm.get("minutes_url") or f"{BASE}/goto?open&id={pm['unique']}",
                         "present": present, "votes": votes})

    meetings.sort(key=lambda m: m["date"], reverse=True)
    # "current" board = roster of the most recent meeting that actually lists one
    # (the newest item is sometimes a workshop with no "Members present" line).
    latest_present = set()
    for m in meetings:
        if m["present"]:
            latest_present = set(m["present"]); break

    # roster rollups. Require a meaningful vote count so one-off non-trustees
    # (e.g. Personnel Commission members at a joint workshop) are excluded, but
    # always keep anyone on the current board.
    MIN_VOTES = 10
    people = sorted({display[k] for k in display})
    trustees = []
    for name in people:
        recs = [(m["date"], v) for m in meetings for v in m["votes"]
                if v["votes"].get(name) in ("Aye", "Nay", "Abstain")]
        if len(recs) < MIN_VOTES and name not in latest_present:
            continue
        aye = sum(1 for _, v in recs if v["votes"][name] == "Aye")
        nay = sum(1 for _, v in recs if v["votes"][name] == "Nay")
        abstain = sum(1 for _, v in recs if v["votes"][name] == "Abstain")
        dates = sorted(d for d, _ in recs)
        trustees.append({
            "name": name, "current": name in latest_present,
            "totals": {"aye": aye, "nay": nay, "abstain": abstain, "total": len(recs)},
            "motions": sum(1 for m in meetings for v in m["votes"] if v["motion_by"] == name),
            "seconds": sum(1 for m in meetings for v in m["votes"] if v["second_by"] == name),
            "first": dates[0], "last": dates[-1],
        })
    trustees.sort(key=lambda t: (not t["current"], -t["totals"]["total"]))

    data = {"district": DISTRICT, "committee": "Governing Board",
            "generated": date.today().isoformat(),
            "meetings": meetings, "trustees": trustees}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2)
    OUT.write_text(payload)
    (OUT.parent / "data.js").write_text("window.DATA = " + payload + ";\n")

    nmeet = len(meetings); nvote = sum(len(m["votes"]) for m in meetings)
    nsplit = sum(v["split"] for m in meetings for v in m["votes"])
    print(f"\nBuilt {nmeet} meetings, {nvote} votes ({nsplit} split), "
          f"{len(trustees)} people ({sum(t['current'] for t in trustees)} current).")
    print("Current board:")
    for t in trustees:
        if t["current"]:
            print(f"  {t['name']:22} votes={t['totals']['total']:4}  "
                  f"aye={t['totals']['aye']:4} nay={t['totals']['nay']:2} abs={t['totals']['abstain']:2}  "
                  f"motions={t['motions']:3}  since {t['first']}")

# ------------------------------------------------------------------ main -----
if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "list":
        get_meetings_list(force=True)
    elif cmd == "fetch":
        fetch_all(get_meetings_list())
    elif cmd == "build":
        build()
    else:
        fetch_all(get_meetings_list())
        build()

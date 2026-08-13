#!/usr/bin/env python3
"""
Parse Cajon Valley USD (CVUSD) BoardDocs meeting-minute PDFs into structured
voting-record JSON for the School Board voter tool.

Usage:  python3 parse.py
Reads every *.pdf in data/pdfs/ and writes docs/data.json.

Adding a meeting = drop its BoardDocs PDF into data/pdfs/ and re-run.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).parent
PDF_DIR = ROOT / "data" / "pdfs"
OUT = ROOT / "docs" / "data.json"

# --- Canonical trustees. Add aliases as name spellings vary in the minutes. ---
TRUSTEES = {
    "James Miller":       ["james miller", "jim miller", "miller"],
    "Karen Clark-Mejia":  ["karen clark-mejia", "karen clark mejia", "clark-mejia", "clark mejia", "mejia"],
    "Anthony Carnevale":  ["anthony carnevale", "tony carnevale", "carnevale"],
    "Jolyana Jirjees":    ["jolyana jirjees", "jirjees"],
    "Lily Schworm":       ["lily schworm", "schworm"],
}

def canonical(raw: str):
    """Map a raw name fragment to a canonical trustee, or None."""
    s = raw.strip().lower().strip(".,;:")
    if not s:
        return None
    for name, aliases in TRUSTEES.items():
        if s == name.lower():
            return name
    # try full-string alias match
    for name, aliases in TRUSTEES.items():
        if s in aliases:
            return name
    # try last-token (surname) match
    last = s.split()[-1] if s.split() else s
    for name, aliases in TRUSTEES.items():
        if last in aliases:
            return name
    return None

def split_names(blob: str):
    """Turn 'James Miller, Karen Clark-Mejia and Lily Schworm' into canonical list."""
    blob = blob.replace(" and ", ", ").replace("&", ",")
    out = []
    for chunk in blob.split(","):
        c = canonical(chunk)
        if c and c not in out:
            out.append(c)
    return out

# ------------------------------------------------------------------ lines ----
def load_lines(pdf_path: Path):
    """Return ordered list of line dicts: {i, page, top, text, uri, t}.

    Lines are in reading order (page, then top-to-bottom). Any timestamped
    YouTube hyperlink anchored on a line is attached as (uri, t seconds).
    Also returns the meeting's main video url.
    """
    lines = []
    main_video = None
    with pdfplumber.open(pdf_path) as pdf:
        for pi, page in enumerate(pdf.pages):
            words = page.extract_words(use_text_flow=True)
            # group words into visual lines by rounded top
            buckets = {}
            for w in words:
                key = round(w["top"] / 3)  # ~3pt tolerance
                buckets.setdefault(key, []).append(w)
            page_lines = []
            for key, ws in buckets.items():
                ws.sort(key=lambda w: w["x0"])
                top = min(w["top"] for w in ws)
                text = " ".join(w["text"] for w in ws).strip()
                page_lines.append({"page": pi, "top": top, "text": text})
            page_lines.sort(key=lambda l: l["top"])
            # attach hyperlinks
            for h in page.hyperlinks:
                uri = h.get("uri", "") or ""
                if "youtu" not in uri:
                    continue
                if main_video is None:
                    main_video = re.sub(r"[?&]si=[^&]*", "", uri).split("&t=")[0].split("?t=")[0]
                m = re.search(r"[?&]t=(\d+)", uri)
                tsec = int(m.group(1)) if m else None
                # find the line this link sits on
                best = min(page_lines, key=lambda l: abs(l["top"] - h["top"]))
                if abs(best["top"] - h["top"]) < 8 and tsec is not None:
                    if best.get("t") is None:
                        best["uri"] = uri
                        best["t"] = tsec
            lines.extend(page_lines)
    for i, l in enumerate(lines):
        l["i"] = i
        l.setdefault("uri", None)
        l.setdefault("t", None)
    return lines, main_video

# ------------------------------------------------------------------ meta -----
def meeting_date(pdf_path: Path, lines):
    # Prefer date in the title line, else derive from filename like 6.9.26.pdf
    joined = " ".join(l["text"] for l in lines[:6])
    m = re.search(r"\((?:\w+,\s*)?(\w+ \d{1,2}, \d{4})\)", joined)
    if m:
        from datetime import datetime
        return datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
    m = re.match(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", pdf_path.stem)
    if m:
        mo, da, yr = (int(x) for x in m.groups())
        yr = yr + 2000 if yr < 100 else yr
        return date(yr, mo, da).isoformat()
    return pdf_path.stem

def members_present(lines):
    for i, l in enumerate(lines):
        if l["text"].lower().startswith("members present"):
            # names may be on same line after the label or the next line
            tail = l["text"].split("present", 1)[1]
            names = split_names(tail)
            j = i + 1
            while len(names) < 3 and j < len(lines) and j < i + 3:
                names += [n for n in split_names(lines[j]["text"]) if n not in names]
                j += 1
            return names
    return list(TRUSTEES.keys())

# ------------------------------------------------------------------ votes ----
HEAD_RE = re.compile(r"^\s*(\d+|[A-Z])\.\s+\S")
MOTION_RE = re.compile(r"\b(?:motion by|moved by)\b", re.I)
SECOND_RE = re.compile(
    r"\b(?:second(?:ed)? by)\s+(.+?)"
    r"(?:[.,;]|\s+(?:with|to\b|and\s+second|Final|Aye|Nay|Abstain|Absent)|$)", re.I)

def parse_votes(lines, present):
    votes = []
    cur_section = ""   # "5. ADOPTION OF AGENDA"
    cur_sub = ""       # "A. Adoption of Agenda"
    cur_link = None    # (uri, t) nearest preceding timestamp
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
                cur_section = txt
                cur_sub = ""
            else:
                cur_sub = txt
        if MOTION_RE.search(txt):
            # gather the vote block: this line + following until Aye/Nay done
            block = [txt]
            j = i + 1
            while j < n and j < i + 8:
                t2 = lines[j]["text"]
                block.append(t2)
                if re.match(r"^(Aye|Nay|Abstain|Absent)\s*:", t2, re.I):
                    # keep consuming consecutive tally lines
                    k = j + 1
                    while k < n and re.match(r"^(Aye|Nay|Abstain|Absent)\s*:", lines[k]["text"], re.I):
                        block.append(lines[k]["text"]); k += 1
                    j = k
                    break
                if HEAD_RE.match(t2) or MOTION_RE.search(t2):
                    break
                j += 1
            vote = build_vote(block, cur_section, cur_sub, cur_link, present)
            if vote:
                votes.append(vote)
            i = max(j, i + 1)
            continue
        i += 1
    return votes

def build_vote(block, section, sub, link, present):
    text = " ".join(block)
    mv = re.search(r"(?:motion by|moved by)\s+([^.,;]+?)(?:,|\s+second|\s+and\s+second|$)", text, re.I)
    motion_by = canonical(mv.group(1)) if mv else None
    sv = SECOND_RE.search(text)
    second_by = canonical(sv.group(1)) if sv else None

    fr = re.search(r"Final Resolution:\s*([^\n]+?)(?:\s+Aye:|\s+Nay:|\s+Abstain:|\s+Absent:|$)", text, re.I)
    result = fr.group(1).strip() if fr else None
    unanimous_phrase = bool(re.search(r"unanimous", text, re.I))

    def tally(label):
        m = re.search(rf"{label}\s*:\s*(.+?)(?:\s+(?:Aye|Nay|Abstain|Absent)\s*:|$)", text, re.I)
        return split_names(m.group(1)) if m else []

    aye, nay, abstain, absent = tally("Aye"), tally("Nay"), tally("Abstain"), tally("Absent")

    inferred = False
    if not (aye or nay or abstain) and unanimous_phrase and present:
        aye = list(present)          # "unanimous vote" with no roll listed
        inferred = True
    if not (aye or nay or abstain):
        return None                  # not an actual recorded vote

    if not result:
        result = "Motion Carries" if len(aye) > len(nay) else "Motion Fails"

    per = {}
    for name in TRUSTEES:
        if name in aye:       per[name] = "Aye"
        elif name in nay:     per[name] = "Nay"
        elif name in abstain: per[name] = "Abstain"
        elif name in absent:  per[name] = "Absent"
        elif name in present: per[name] = "—"      # present but not recorded
        else:                 per[name] = "Absent"

    item = sub or section or "Agenda item"
    item = re.sub(r"\s+", " ", item).strip()
    split = len(set(v for v in [aye and 'a', nay and 'n'] if v)) > 1 or (bool(nay) or bool(abstain))
    return {
        "section": re.sub(r"\s+", " ", section).strip(),
        "item": item,
        "motion_by": motion_by,
        "second_by": second_by,
        "result": result,
        "unanimous": not (nay or abstain),
        "split": bool(nay or abstain),
        "inferred": inferred,
        "video": (link[0] if link else None),
        "t": (link[1] if link else None),
        "votes": per,
    }

# ------------------------------------------------------------------ main -----
def main():
    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    if not pdfs:
        print("No PDFs in data/pdfs/", file=sys.stderr); sys.exit(1)
    meetings = []
    for p in pdfs:
        lines, video = load_lines(p)
        present = members_present(lines)
        mdate = meeting_date(p, lines)
        votes = parse_votes(lines, present)
        meetings.append({
            "date": mdate, "source": p.name, "video": video,
            "present": present, "votes": votes,
        })
        print(f"{p.name}: {mdate}  present={len(present)}  votes={len(votes)}  "
              f"split={sum(v['split'] for v in votes)}  "
              f"linked={sum(bool(v['video']) for v in votes)}")
    meetings.sort(key=lambda m: m["date"], reverse=True)

    # per-trustee rollups
    trustees = []
    for name in TRUSTEES:
        recs = []
        for m in meetings:
            for v in m["votes"]:
                if v["votes"].get(name) in ("Aye", "Nay", "Abstain"):
                    recs.append({"date": m["date"], **v})
        aye = sum(1 for r in recs if r["votes"][name] == "Aye")
        nay = sum(1 for r in recs if r["votes"][name] == "Nay")
        abstain = sum(1 for r in recs if r["votes"][name] == "Abstain")
        trustees.append({
            "name": name,
            "totals": {"aye": aye, "nay": nay, "abstain": abstain, "total": len(recs)},
            "motions": sum(1 for m in meetings for v in m["votes"] if v["motion_by"] == name),
            "seconds": sum(1 for m in meetings for v in m["votes"] if v["second_by"] == name),
        })

    data = {
        "district": "Cajon Valley Union School District",
        "generated": date.today().isoformat(),
        "meetings": meetings,
        "trustees": trustees,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2)
    OUT.write_text(payload)
    # data.js lets the site work both when served (GitHub Pages) and opened
    # directly from disk (file://), where fetch() is blocked.
    (OUT.parent / "data.js").write_text("window.DATA = " + payload + ";\n")
    print(f"\nWrote {OUT}  ({len(meetings)} meetings, {sum(len(m['votes']) for m in meetings)} votes)")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Phase 2: trustee remarks from the official minutes.

Reads the cached minutes (data/minutes/*.html) and docs/data.json, finds every
line where a trustee speaks ("Lily Schworm commented ...", "Trustee Miller
asked ..."), and attaches it either to the vote it came before or, when the
item had no vote (Board Reports, Future Agenda Items, ...), to that section.

Writes docs/remarks.js (window.REMARKS = {...}), loaded by the site only when a
visitor opens remarks; docs/remarks_index.js, a small index loaded with the page;
and data/remarks_check.md, a readable list for checking against the minutes.

Rules (decided with the owner, Dec 2026):
  * Only trustee speech is published. Other speakers' lines are replaced by a
    count marker ("2 remarks by others; see minutes").
  * Speakers are matched by full name or by a title + surname ("Trustee
    Carnevale"). Ambiguous strings are dropped, never guessed.
  * Remarks under closed session, student discipline, personnel and public
    comment / communications items are left out (private individuals).
  * Remarks are labeled by the style of that meeting's minutes: a clerk's
    summary, or near-word-for-word text that may contain transcription errors.

Run after `python3 boarddocs.py build`:  python3 remarks.py
"""
import json, re, sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import boarddocs as B

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "docs" / "data.json"
OUT_JS = ROOT / "docs" / "remarks.js"
OUT_INDEX = ROOT / "docs" / "remarks_index.js"
CHECK = ROOT / "data" / "remarks_check.md"

# Speech verbs that open a remark. Procedural verbs (moved, seconded,
# motioned) are left out: the motion and second are already in the vote record.
VERBS = (r"commented|stated|asked|shared|thanked|requested|said|added|noted|responded|"
         r"explained|clarified|expressed|inquired|would like|wanted|questioned|suggested|"
         r"mentioned|agreed|reported|announced|recommended|spoke|indicated|congratulated|"
         r"welcomed|acknowledged|appreciated|discussed|requests|commends|replied|answered|"
         r"believes|feels|felt|thinks|wished|encouraged|invited|attended|visited")
TITLES = r"(?:Governing Board President|Board President|Vice President|President|Clerk|Trustee|Trusted|Board Member)"
SPEAKER_RE = re.compile(
    rf"^\s*(?P<title>(?:{TITLES}\s+)*)"
    rf"(?P<name>(?:Dr\.|Mr\.|Mrs\.|Ms\.)?\s?[A-Z][\w.'\-’]*(?:\s[A-Z][\w.'\-’]*){{0,2}}?)"
    rf"\s*,?\s+(?P<verb>{VERBS})\b")

# Full names (lower-case) accepted without a title. Typos seen in the minutes
# are listed explicitly so nothing is matched by surname alone.
FULL_NAMES = {
    "Karen Clark-Mejia": ["karen clark-mejia", "karen clark mejia", "karen mejia",
                          "karen mejia-clark", "karen mejia clark"],
    "James Miller": ["james miller", "jim miller"],
    "Anthony Carnevale": ["anthony carnevale", "tony carnevale", "antony carnevale",
                          "aanthony carnevale"],
    "Jolyana Jirjees": ["jolyana jirjees", "jolyana jirjess"],
    "Lily Schworm": ["lily schworm"],
    "Jo Alegria": ["jo alegria"],
    "Tamara Otero": ["tamara otero", "tamera otero", "tamra otero"],
    "Jill Barto": ["jill barto", "jill barto barto"],
    "Suzanne Mullins": ["suzanne mullins"],
    "Justin Slagle": ["justin slagle"],
    "Deanne Markle": ["deanne markle"],
}
# Surnames accepted only after a title ("Trustee Miller", "President Mejia").
TITLED_SURNAMES = {
    "clark-mejia": "Karen Clark-Mejia", "mejia": "Karen Clark-Mejia",
    "miller": "James Miller", "carnevale": "Anthony Carnevale",
    "jirjees": "Jolyana Jirjees", "jirjess": "Jolyana Jirjees",
    "schworm": "Lily Schworm", "alegria": "Jo Alegria", "otero": "Tamara Otero",
    "barto": "Jill Barto", "mullins": "Suzanne Mullins", "slagle": "Justin Slagle",
    "markle": "Deanne Markle",
}
FULL_LOOKUP = {alias: canon for canon, al in FULL_NAMES.items() for alias in al}

# Items whose remarks are never published: they involve private individuals
# (students, employees, public speakers) or confidential matters.
SENSITIVE_RE = re.compile(
    r"closed\s+session|expul|readmi|student\s+(?:discipline|matter|suspension)|stipulat|"
    r"personnel\s+items|public\s+employee|grievance|retirement|"
    r"public\s+(?:comment|participation)|^\s*\d+\.\s*communications?\b|moment\s+of\s+silence|"
    r"(?:^|\s)(?:[A-Z]\.\s*)?recognitions?\b(?!\s+of\s+science)|in\s+memor|"
    r"qualifications\s+of\s+candidates",   # trustees assessing named applicants (owner to decide)
    re.I | re.M)

# Lines that are motions or seconds are already shown in the vote record.
PROCEDURAL = {"motioned", "moved", "seconded", "made"}
# The clerk narrating an action, not the trustee speaking. Shown as an
# "other line" marker. "and" = a joint line ("X and Y presented"); "was" =
# "was absent / was nominated"; "(" = an attendance list.
NOT_SPEECH = {"adjourned", "called", "administered", "nominated", "accepted", "recused",
              "excused", "stepped", "remains", "interpreted", "amended", "modified",
              "withdrew", "and", "for", "was"}

FIRST_PERSON = re.compile(r"\b(I|I’m|I'm|I’ll|I'll|I’ve|I've|my)\b")
MIXED_MIN = 0.2       # share of first-person lines that marks a "summary" meeting as mixed
TRANSCRIPT_MIN = 25   # a meeting with this many "X commented" lines reads like a transcript


def speaker_of(text):
    """Canonical trustee name if the line opens with a trustee speaking, else
    'OTHER' if it opens with someone else speaking, else None."""
    # the clerk sometimes fuses name and verb ("Carlos Villegascommented")
    text = re.sub(r"([a-z])(commented|stated|asked|shared)\b", r"\1 \2", text)

    # 1) A trustee: an accepted name, then a lower-case word ("Jo Alegria
    #    appreciates ...", "Trustee Miller stated ..."). Any verb is fine, but a
    #    comma right after the name means "Name, parent, shared" (public speaker).
    tm = re.match(rf"^\s*((?:{TITLES}\s+)*)(.*)$", text)
    titled = bool(tm.group(1).strip())
    toks = tm.group(2).split()
    for k in (3, 2, 1):
        if len(toks) <= k or toks[k - 1].endswith(","):
            continue
        nxt = toks[k]
        if not re.match(r"[a-z(]", nxt):
            continue
        word = re.sub(r"[^a-z\-]", "", nxt.split("…")[0].lower())
        cand = re.sub(r"\s+", " ", " ".join(toks[:k])).strip(".:").lower()
        canon = FULL_LOOKUP.get(cand)
        if not canon and titled and k == 1:
            canon = TITLED_SURNAMES.get(cand)
        if canon:
            if word in PROCEDURAL:
                return "SKIP"
            if nxt.startswith("(") or word in NOT_SPEECH or \
                    re.match(r"is\s+(absent|not present)", " ".join(toks[k:k + 3])):
                return "OTHER"
            return canon

    # 2) Someone else speaking.
    m = SPEAKER_RE.match(text)
    if not m:
        return None
    name = re.sub(r"\s+", " ", m.group("name")).strip()
    titled = bool(m.group("title").strip())
    low = name.lower()
    if low in FULL_LOOKUP:
        return FULL_LOOKUP[low]
    if titled:
        toks = low.split()
        if len(toks) == 1 and toks[0] in TITLED_SURNAMES:
            return TITLED_SURNAMES[toks[0]]
        if toks and toks[-1] in TITLED_SURNAMES:
            return "AMBIGUOUS"      # e.g. "Trustee MIller" is fine above; odd first names are not
    # a roster surname with a different first name ("Emily Schworm") is not a trustee
    if low.split()[-1] in TITLED_SURNAMES:
        return "AMBIGUOUS"
    return "OTHER"


def clean_section(s):
    return re.sub(r"^\s*(\d+|[A-Z])\.\s*", "", s or "").strip()


def section_label(s):
    """Numbered sections are ALL CAPS ("BOARD REPORTS"). A numbered line in
    mixed case is a list entry (e.g. a candidate's name), not a section."""
    c = clean_section(s)
    return c if c and not re.search(r"[a-z]", c) else ""


def main():
    data = json.loads(DATA.read_text())
    tenure = {t["name"]: (t["first"], t["last"]) for t in data["trustees"]}
    by_id = {m["id"]: m for m in data["meetings"]}
    meta = {m["unique"]: m for m in B.get_meetings_list()}

    out = {}
    stats = Counter()
    dropped = Counter()
    check = []

    for mid, m in sorted(by_id.items(), key=lambda kv: kv[1]["date"]):
        mm = meta.get(mid)
        if not mm:
            continue
        p = B.cache_path(mm)
        if not p.exists():
            continue
        lines, _ = B.html_to_lines(p.read_text())
        raw_votes = B.parse_meeting_lines(lines, keep_pos=True)
        if len(raw_votes) != len(m["votes"]):
            sys.exit(f"vote count mismatch for {m['date']} {mid}: "
                     f"{len(raw_votes)} parsed vs {len(m['votes'])} in data.json")
        for rv, dv in zip(raw_votes, m["votes"]):
            if rv["item"] != dv["item"]:
                sys.exit(f"vote order mismatch for {m['date']}: {rv['item']!r} vs {dv['item']!r}")
        starts = {rv["_line"]: (k, rv["_end"]) for k, rv in enumerate(raw_votes)}

        ncommented = sum(1 for l in lines if re.search(r"^\S.{0,60}?\bcommented\b", l["text"]))
        style = "transcript" if ncommented >= TRANSCRIPT_MIN else "summary"
        d0 = date.fromisoformat(m["date"])

        def in_tenure(name):
            f, l = tenure.get(name, (None, None))
            if not f:
                return False
            return (date.fromisoformat(f) - timedelta(days=45) <= d0
                    <= date.fromisoformat(l) + timedelta(days=45))

        vote_remarks = defaultdict(list)
        other_groups = []                # [{section, heading, after, entries}]
        section, heading = "", ""
        after_item = ""                  # set right after a vote, until a new item starts
        pending = []                     # entries collected for the current segment
        last_vote = [None, ""]           # (index, heading) of the most recent vote

        def push(entry):
            if "o" in entry and pending and "o" in pending[-1]:
                pending[-1]["o"] += 1
            else:
                pending.append(entry)

        def flush_other(attach_prev=True):
            nonlocal pending
            if any("s" in e for e in pending):
                ctx = "\n".join([section, heading, after_item])
                if SENSITIVE_RE.search(ctx):
                    dropped["sensitive section"] += sum(1 for e in pending if "s" in e)
                elif (attach_prev and after_item and last_vote[0] is not None
                      and heading and heading == last_vote[1]):
                    # discussion the clerk recorded after the vote, under the same
                    # item heading, with no further vote on that item
                    vote_remarks[last_vote[0]] = (vote_remarks.get(last_vote[0], [])
                                                  + [{"a": 1}] + trim(pending))
                    stats["after-vote attached"] += sum(1 for e in pending if "s" in e)
                else:
                    other_groups.append({"section": section_label(section),
                                         "heading": clean_section(heading),
                                         "after": after_item,
                                         "entries": trim(pending)})
            pending = []

        i, n = 0, len(lines)
        while i < n:
            l = lines[i]
            txt = l["text"]
            if i in starts:
                k, end = starts[i]
                v = m["votes"][k]
                ctx = "\n".join([section, heading, v["section"], v["item"]])
                if any("s" in e for e in pending):
                    if after_item:
                        # remarks after a vote with no new item in between: we
                        # can't tell which vote they belong to; keep them unattached
                        flush_other(attach_prev=False)
                    elif SENSITIVE_RE.search(ctx):
                        dropped["sensitive item"] += sum(1 for e in pending if "s" in e)
                    else:
                        vote_remarks[k] = trim(pending)
                pending = []
                after_item = v["item"] or clean_section(heading)
                last_vote[:] = [None if SENSITIVE_RE.search(ctx) else k, heading]
                i = max(end, i + 1)
                continue

            hm = B.HEAD_RE.match(txt)
            if hm and hm.group(1).isdigit() and not section_label(txt):
                hm = None       # a numbered list entry ("1. Jenny Earle, ..."), not a section
            spk = None if hm else speaker_of(txt)
            if hm:
                flush_other()
                if hm.group(1).isdigit():
                    section, heading = txt, ""
                else:
                    heading = txt
                after_item = ""
            elif spk is None and (B.is_title_like(txt) or re.match(r"it is recommended", txt, re.I)):
                # right after a vote, an unlettered title or recommendation starts
                # the next item. Inside an item it is just repeated item text
                # (the clerk often restates the recommendation before the motion).
                if after_item:
                    flush_other()
                    if B.is_title_like(txt):
                        heading = txt
                    after_item = ""
            elif spk in tenure and spk not in ("OTHER", "AMBIGUOUS"):
                if in_tenure(spk):
                    e = {"s": spk, "x": txt}
                    if l.get("t"):
                        e["t"] = l["t"]
                    push(e)
                    stats["trustee lines"] += 1
                else:
                    dropped["outside tenure"] += 1
                    push({"o": 1})
            elif spk == "AMBIGUOUS":
                dropped["ambiguous speaker"] += 1
                push({"o": 1})
            elif spk == "OTHER" or (spk is None and not hm):
                push({"o": 1})          # anyone else, or a clerk's note between remarks
            i += 1
        flush_other()

        if vote_remarks or other_groups:
            if style == "summary":
                # late-2023/2024 minutes mix clerk summaries with near-quotes
                xs = [e["x"] for es in list(vote_remarks.values()) + [g["entries"] for g in other_groups]
                      for e in es if "s" in e]
                fp = sum(1 for x in xs if FIRST_PERSON.search(x)) / max(1, len(xs))
                if fp >= MIXED_MIN:
                    style = "mixed"
            stats["style " + style] += 1
            out[mid] = {"style": style,
                        "votes": {str(k): v for k, v in sorted(vote_remarks.items())},
                        "other": other_groups}
            stats["meetings"] += 1
            stats["attached to votes"] += sum(1 for v in vote_remarks.values() for e in v if "s" in e)
            stats["votes with remarks"] += len(vote_remarks)
            stats["unattached"] += sum(1 for g in other_groups for e in g["entries"] if "s" in e)
            check.append(check_block(m, style, vote_remarks, other_groups))

    payload = {
        "generated": date.today().isoformat(),
        "labels": {
            "summary": "Clerk's summary from the official minutes, not a word-for-word quote.",
            "mixed": "From the official minutes. Some lines are the clerk's summary and some are "
                     "close to word-for-word; check the video.",
            "transcript": "Near word-for-word text from the official minutes. It may contain "
                          "transcription errors; check the video.",
        },
        "meetings": out,
    }
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    OUT_JS.write_text("window.REMARKS = " + js + ";\n")
    # small index loaded with the page: which votes have remarks, and which
    # trustees have remarks outside votes (the full file loads on demand)
    index = {"votes": {mid: {k: sum(1 for e in es if "s" in e) for k, es in r["votes"].items()}
                       for mid, r in out.items() if r["votes"]},
             "trustees": sorted({e["s"] for r in out.values() for g in r["other"]
                                 for e in g["entries"] if "s" in e})}
    OUT_INDEX.write_text("window.REMARKS_INDEX = " +
                         json.dumps(index, separators=(",", ":")) + ";\n")
    CHECK.write_text("# Trustee remarks: check list\n\nGenerated by remarks.py. One section per "
                     "meeting; read against the minutes.\n\n" + "\n".join(check))

    print(f"Wrote {OUT_JS.relative_to(ROOT)} ({OUT_JS.stat().st_size/1e6:.2f} MB) "
          f"and {CHECK.relative_to(ROOT)}")
    for k, v in stats.items():
        print(f"  {k:20} {v}")
    print("  left out:", dict(dropped))


def trim(entries):
    """Drop leading/trailing 'others' markers; keep the ones between trustee lines."""
    es = [dict(e) for e in entries]
    while es and "o" in es[0]:
        es.pop(0)
    while es and "o" in es[-1]:
        es.pop()
    return es


def check_block(m, style, vote_remarks, other_groups):
    out = [f"## {m['date']} {m['name']} ({style})", ""]
    for k, es in sorted(vote_remarks.items()):
        out.append(f"**Vote: {m['votes'][k]['item']}**")
        out += [f"- {e['x']}" if "s" in e else ("- _(after the vote)_" if "a" in e
                else f"- _[{e['o']} other line(s)]_") for e in es]
        out.append("")
    for g in other_groups:
        label = g["heading"] or g["section"]
        if g["after"]:
            label += f" (after the vote on {g['after']})"
        out.append(f"**{label}**")
        out += [f"- {e['x']}" if "s" in e else f"- _[{e['o']} other line(s)]_" for e in g["entries"]]
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    main()

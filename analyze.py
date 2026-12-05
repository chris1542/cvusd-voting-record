#!/usr/bin/env python3
"""Phase 1: voting relationships (no audio).

    python3 analyze.py

Reads docs/data.json (built by boarddocs.py). Writes:
    docs/relations.json, docs/relations.js   PUBLIC: agreement and majority figures
    data/topics.json                         GIT-IGNORED: topic tag for every vote
    data/topics_review.csv                   GIT-IGNORED: one row per vote, for checking tags
    data/topics_summary.md                   GIT-IGNORED: Nay rate / motions by topic

Definitions (the same for every trustee):
- Only Aye and Nay are compared. Abstain, Absent and "not recorded" are left out.
- "Contested" votes: at least one Aye AND at least one Nay. (The site's "split" also
  counts votes split only by an abstention. With abstains left out, those would count
  as agreement for every pair, so they are excluded here.)
- Agreement for a pair = votes where both voted the same / votes where both voted
  Aye or Nay. Computed on contested votes and on all votes.
- With the majority = the trustee voted with the larger side among Aye/Nay votes.
  Ties (e.g. 2-2) are left out.
- Board year: runs from Dec 8 to the next Dec 7. The board reorganizes, and newly
  elected trustees are seated, at the second-week-of-December meeting.

Topic tags are keyword rules (first match wins). They are NOT published yet: the
owner reviews data/topics_review.csv first.
"""
import csv, json, re
from collections import Counter, defaultdict
from datetime import date, datetime
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "docs" / "data.json"
OUT_JSON = ROOT / "docs" / "relations.json"
OUT_JS = ROOT / "docs" / "relations.js"
TOPICS_JSON = ROOT / "data" / "topics.json"
TOPICS_CSV = ROOT / "data" / "topics_review.csv"
TOPICS_MD = ROOT / "data" / "topics_summary.md"
CAST = ("Aye", "Nay")

# ------------------------------------------------------------------ topics ---
# (topic, field, regex). field: "section" or "text" (item title + description).
# Order matters: the first rule that matches wins.
TOPIC_RULES = [
    ("Closed session report-out", "section", r"closed session"),
    ("Closed session report-out", "text",    r"^\W*\w?\.?\s*report out of closed session"),
    ("Student discipline",        "section", r"student discipline"),
    ("Student discipline",        "text",    r"\b(expul|expel|readmission|student matter|RH ?#)"),
    ("Board procedure",           "text",    r"(adoption|approval) of (the )?agenda|approve:? (the )?agenda|board meeting minutes|\bminutes\b|consent agenda"
                                             r"|\belect(ion)?:? (president|vice president|clerk)|\b(president|vice president|clerk)\b.*education code"
                                             r"|reorganization|board member compensation|governance handbook|meeting (calendar|schedule|dates)"
                                             r"|censure|board (self[- ]evaluation|norms)|appoint(ment)? .*(trustee|board member)|provisional appointment"
                                             r"|governing board member|\bCSBA\b|proclamation|superintendent as secretary|board representative"),
    ("Policy",                    "text",    r"board polic|\bBP ?\d|administrative regulation|\bAR ?\d|bylaw|first reading|second reading"
                                             r"|williams settlement|uniform complaint"),
    ("Personnel & labor",         "text",    r"\bpersonnel\b|position|job description|bargain|\bCSEA\b|\bCTA\b|collective|salary|salaries"
                                             r"|employment (agreement|contract)|superintendent'?s? (contract|evaluation|employment)"
                                             r"|layoff|lay off|declaration of need|internship permit|credential|classified|certificated|\bstaffing\b|\bMOU\b.*(association|union)|health benefits"),
    ("Budget & finance",          "text",    r"budget|interim report|warrant|interfund|audit|\bbonds?\b|financ|\bfees?\b|\btax\b|revenue"
                                             r"|annual authorizations|\bLCFF\b|apportion|unaudited actuals|investment|\bgann\b|cash flow|borrow"
                                             r"|travel and conference|\bclaims?\b|gifts? and donations|donation|categorical aid|insurance"),
    ("Facilities & construction", "text",    r"facilit|construct|change orders?|remodel|architect|engineering|relocatable|moderniz"
                                             r"|\broof|solar|\bHVAC\b|playground|paving|\bfield\b|portable|school site|real property|\blease\b|surplus|bus charging"),
    ("Curriculum & instruction",  "text",    r"curricul|instruction|\bmath|reading|literacy|\bSARC\b|accountability report|student achievement|\bSPSA\b|single plan"
                                             r"|\bLCAP\b|local control accountability|textbook|instructional materials|course|academ|school year calendar|student teach|learning|\bgrant\b"
                                             r"|special education|\bSELPA\b|nonpublic|english learner|after[- ]school|summer school|preschool|college|career|world of work"),
    ("Contracts & purchasing",    "text",    r"agreement|contract|\bMOU\b|renew|ratif|consult|purchase|award bid|\bbid\b|services|legal|vendor|piggyback|\bCMAS\b|license"),
]
TOPIC_ORDER = [t for t, _, _ in TOPIC_RULES]
TOPIC_ORDER = list(dict.fromkeys(TOPIC_ORDER)) + ["Other"]

def tag_topic(v):
    """Section rules first, then text rules on the item title, then on the
    description. Descriptions often say "...approve the consent agenda...", so
    the title must win over the description."""
    for where in ("item", "desc"):
        hay = v.get(where) or ""
        for topic, field, rx in TOPIC_RULES:
            if field == "section":
                if where == "item" and re.search(rx, v.get("section") or "", re.I):
                    return topic, "section: " + (v.get("section") or "")
                continue
            m = re.search(rx, hay, re.I)
            if m:
                return topic, f"{where}: {m.group(0)}"
    return "Other", ""

# --------------------------------------------------------------- helpers ---
def board_year_start(iso):
    d = date.fromisoformat(iso)
    return d.year if (d.month, d.day) >= (12, 8) else d.year - 1

def board_year_label(y):
    return f"Dec {y} – Dec {y + 1}"

def is_contested(votes):
    vals = set(votes.values())
    return "Aye" in vals and "Nay" in vals

def new_tally():
    return {"agree": 0, "n": 0}

def pct(t):
    return round(100 * t["agree"] / t["n"], 1) if t["n"] else None

def main():
    d = json.loads(DATA.read_text())
    trustees = [t["name"] for t in d["trustees"]]
    roster = set(trustees)  # drops Personnel Commission members seen at joint workshops
    current = [t["name"] for t in d["trustees"] if t["current"]]

    # pairs[basis][(a,b)] and by_year[y][basis][(a,b)]
    pairs = {"contested": defaultdict(new_tally), "all": defaultdict(new_tally)}
    major = {"contested": defaultdict(new_tally), "all": defaultdict(new_tally)}
    by_year = defaultdict(lambda: {"contested": defaultdict(new_tally), "all": defaultdict(new_tally),
                                   "maj_contested": defaultdict(new_tally), "maj_all": defaultdict(new_tally),
                                   "votes": 0, "contested_votes": 0, "members": set()})
    n_votes = n_contested = 0
    topics, review = {}, []
    topic_stats = defaultdict(lambda: defaultdict(Counter))  # name -> topic -> counter

    for m in d["meetings"]:
        y = board_year_start(m["date"])
        for i, v in enumerate(m["votes"]):
            vid = f'{m["id"]}#{i}'
            topic, why = tag_topic(v)
            topics[vid] = topic
            review.append(dict(vote_id=vid, date=m["date"], section=v["section"], item=v["item"],
                               topic=topic, matched=why, contested="yes" if is_contested(v["votes"]) else "",
                               desc=(v.get("desc") or "")[:300]))

            cast = {n: x for n, x in v["votes"].items() if x in CAST and n in roster}
            if not cast:
                continue
            n_votes += 1
            contested = is_contested(cast)
            n_contested += contested
            Y = by_year[y]
            Y["votes"] += 1
            Y["contested_votes"] += contested
            Y["members"].update(cast)

            bases = ["all"] + (["contested"] if contested else [])
            for a, b in combinations(sorted(cast), 2):
                same = cast[a] == cast[b]
                for basis in bases:
                    for store in (pairs[basis], Y[basis]):
                        store[(a, b)]["n"] += 1
                        store[(a, b)]["agree"] += same

            ayes = sum(1 for x in cast.values() if x == "Aye")
            nays = len(cast) - ayes
            if ayes != nays:
                side = "Aye" if ayes > nays else "Nay"
                for n, x in cast.items():
                    for basis in bases:
                        for store in (major[basis], Y["maj_" + basis]):
                            store[n]["n"] += 1
                            store[n]["agree"] += x == side

            for n, x in v["votes"].items():
                if n in roster and x in ("Aye", "Nay", "Abstain"):
                    s = topic_stats[n][topic]
                    s["votes"] += 1
                    s[x] += 1
            for role in ("motion_by", "second_by"):
                if v.get(role):
                    topic_stats[v[role]][topic][role] += 1

    def pair_out(store):
        out = {}
        for (a, b), t in sorted(store.items()):
            out[f"{a}|{b}"] = {"agree": t["agree"], "n": t["n"], "pct": pct(t)}
        return out

    def maj_out(store):
        return {n: {"with": t["agree"], "n": t["n"], "pct": pct(t)} for n, t in sorted(store.items())}

    years = []
    for y in sorted(by_year):
        Y = by_year[y]
        years.append(dict(start=y, label=board_year_label(y), votes=Y["votes"],
                          contested_votes=Y["contested_votes"], members=sorted(Y["members"]),
                          pairs={"contested": pair_out(Y["contested"]), "all": pair_out(Y["all"])},
                          majority={"contested": maj_out(Y["maj_contested"]), "all": maj_out(Y["maj_all"])}))

    rel = dict(
        generated=datetime.now().isoformat(timespec="seconds"),
        source_generated=d.get("generated"),
        definitions=dict(
            compared="Only Aye and Nay votes are compared. Abstain, Absent and not-recorded votes are left out.",
            contested="A contested vote has at least one Aye and at least one Nay.",
            agreement="Of the votes where both trustees voted Aye or Nay, the share where they voted the same way.",
            majority="Of the votes a trustee cast (Aye or Nay), the share on the larger side. Tied votes are left out.",
            board_year="A board year runs from Dec 8 to the next Dec 7, so it starts with the December reorganization meeting (always held Dec 8 or later in this data)."),
        totals=dict(votes=n_votes, contested=n_contested),
        trustees=trustees, current=current,
        pairs={"contested": pair_out(pairs["contested"]), "all": pair_out(pairs["all"])},
        majority={"contested": maj_out(major["contested"]), "all": maj_out(major["all"])},
        years=years,
    )
    OUT_JSON.write_text(json.dumps(rel, indent=1, ensure_ascii=False))
    OUT_JS.write_text("window.RELATIONS = " + json.dumps(rel, ensure_ascii=False) + ";\n")

    # ---- internal topic outputs ----
    TOPICS_JSON.write_text(json.dumps(topics, indent=0))
    with TOPICS_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(review[0]))
        w.writeheader()
        w.writerows(review)
    tc = Counter(topics.values())
    L = ["# Topic tags: summary (INTERNAL, not published)", "",
         "Automatic keyword tags. Check `topics_review.csv` before using these anywhere public.", "",
         "| Topic | Votes |", "|---|---|"] + [f"| {t} | {tc[t]} |" for t in TOPIC_ORDER]
    L += ["", "## Current board: by topic", "",
          "Nay % = Nay / (Aye + Nay + Abstain) on votes in that topic.", ""]
    for n in current:
        L += [f"### {n}", "", "| Topic | Votes | Nay | Nay % | Abstain | Motions | Seconds |",
              "|---|---|---|---|---|---|---|"]
        for t in TOPIC_ORDER:
            s = topic_stats[n][t]
            if not s["votes"]:
                continue
            L.append(f'| {t} | {s["votes"]} | {s["Nay"]} | {100*s["Nay"]/s["votes"]:.1f}% | {s["Abstain"]} '
                     f'| {s["motion_by"]} | {s["second_by"]} |')
        L.append("")
    TOPICS_MD.write_text("\n".join(L))

    # ---- console summary ----
    print(f"votes with any Aye/Nay: {n_votes}; contested: {n_contested}")
    print("current board, contested votes:")
    for a, b in combinations(current, 2):
        k = "|".join(sorted((a, b)))
        c, al = rel["pairs"]["contested"].get(k), rel["pairs"]["all"].get(k)
        print(f"  {a:18} & {b:18} contested {c['pct']:5}% of {c['n']:3}   all {al['pct']:5}% of {al['n']}")
    print("with the majority (contested / all):")
    for n in current:
        c, al = rel["majority"]["contested"][n], rel["majority"]["all"][n]
        print(f"  {n:18} {c['pct']:5}% of {c['n']:3}   {al['pct']:5}% of {al['n']}")
    print("topics:", dict(tc.most_common()))
    print("relations.js size:", OUT_JS.stat().st_size, "bytes")

if __name__ == "__main__":
    main()

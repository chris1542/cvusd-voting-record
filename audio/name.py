#!/usr/bin/env python3
"""
Phase 4, step 6: name each meeting's speakers from the saved embeddings (no audio).

    .venv/bin/python audio/name.py                      # every meeting with an .emb.json
    .venv/bin/python audio/name.py 20250909 20251007    # just these
    .venv/bin/python audio/name.py --gate               # pilot regression check (see below)

Same rule as the pilot (match.py): a trustee's voice profile is the average of their
enrollment clips from OTHER meetings only; a speaker cluster gets a trustee's name only
if similarity >= 0.55 AND it beats the runner-up by 0.05. Otherwise it stays unnamed.

Meetings with an answer key (near-verbatim minutes) are also scored, leave-one-out.
--gate rebuilds the three pilot scores using only the other two pilot meetings, as the
pilot did; they must come out 97.9 / 96.4 / 95.9 % correct.

Writes audio_work/<name>.named.json and audio_work/name_report.json.
"""
import json, sys
from collections import Counter, defaultdict

import numpy as np

import match as M

WORK = M.WORK
THRESH, MARGIN = 0.55, 0.05
PILOT = ["20250909", "20251007", "20241217"]


def emb(d):
    return json.loads((WORK / f"{d}.emb.json").read_text())


def profiles(train):
    clips = defaultdict(list)
    for d in train:
        for c in emb(d)["enroll"]:
            clips[c["speaker"]].append(np.asarray(c["v"], dtype=np.float32))
    return {s: M.unit(np.mean(v, axis=0)) for s, v in clips.items() if len(v) >= 3}, \
           {s: len(v) for s, v in clips.items()}


def name_meeting(d, train):
    prof, nclips = profiles(train)
    E = emb(d)
    diar = json.loads((WORK / f"{d}.diar.json").read_text())["turns"]
    sims = {c: {t: float(M.unit(v) @ p) for t, p in prof.items()} for c, v in E["clusters"].items()}
    name = {}
    for c, row in sims.items():
        ranked = sorted(row.items(), key=lambda x: -x[1])
        if ranked and ranked[0][1] >= THRESH and (len(ranked) < 2 or ranked[0][1] - ranked[1][1] >= MARGIN):
            name[c] = ranked[0][0]
    talk = Counter()
    for s, e, c in diar:
        if c in name:
            talk[name[c]] += e - s
    out = {"name": d, "profiles_from": train, "enroll_clips": nclips, "threshold": THRESH, "margin": MARGIN,
           "clusters": {c: {"trustee": name.get(c),
                            "top": [[t, round(v, 3)] for t, v in sorted(sims[c].items(), key=lambda x: -x[1])[:3]]}
                        for c in sims},
           "speaking_minutes": {t: round(v / 60, 1) for t, v in talk.most_common()}}
    kf = WORK / f"{d}.key.json"
    if kf.exists():
        key = json.loads(kf.read_text())["words"]
        M.turn_at.cache.clear()           # the cache is keyed by id(); clear it per meeting
        words = [(s, e, spk, M.turn_at(diar, (s + e) / 2)) for s, e, spk in key]
        comp = defaultdict(Counter)
        for _, _, truth, c in words:
            if c:
                comp[c]["OTHER" if truth.startswith("OTHER:") else truth] += 1
        oracle = {c: cnt.most_common(1)[0][0] for c, cnt in comp.items()}
        out["score"] = M.score(words, name)
        out["oracle"] = M.score(words, {c: t for c, t in oracle.items() if t != "OTHER"})
    return out


def main(args):
    gate = "--gate" in args
    names = [a for a in args if not a.startswith("--")]
    if gate:
        names = PILOT
    elif not names:
        names = sorted(p.name.split(".")[0] for p in WORK.glob("*.emb.json"))
    keyed = sorted(p.name.split(".")[0] for p in WORK.glob("*.emb.json") if emb(p.name.split(".")[0])["enroll"])
    report = []
    for d in names:
        train = [x for x in (PILOT if gate else keyed) if x != d]
        r = name_meeting(d, train)
        if not gate:
            tmp = WORK / f"{d}.named.tmp"
            tmp.write_text(json.dumps(r, indent=1))
            tmp.rename(WORK / f"{d}.named.json")
        report.append(r)
        sc = r.get("score")
        line = f"{d}: named {sorted(set(v['trustee'] for v in r['clusters'].values() if v['trustee']))}"
        if sc:
            line += (f"\n    correct {sc['correct']}%  wrong {sc['wrong']}%  unnamed {sc['unnamed']}%  "
                     f"precision {sc['precision']}%  false-named {sc['false_named_words']}  "
                     f"(ceiling {r['oracle']['correct']}%)")
        print(line, flush=True)
    if not gate:
        (WORK / "name_report.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])

#!/usr/bin/env python3
"""
Phase 3 pilot, step 4: name the diarization speakers and score against the key.

    .venv/bin/python audio/match.py 20250909 20251007 20241217

For each TEST meeting, trustee voice profiles are built only from the OTHER
meetings given (leave-one-out), so no meeting is scored with its own answers:
  1. Enrollment: from the other meetings' answer keys, take runs where one trustee
     speaks for 4-15 s; embed each clip (WeSpeaker ResNet34); average -> profile.
  2. Each pyannote speaker in the test meeting: embed its longest turns; average.
  3. A speaker is named a trustee only if its similarity to that profile is at
     least THRESH and beats the runner-up by MARGIN. Otherwise it stays unnamed.
  4. Score every key word: predicted = trustee named for the turn it falls in.

Metrics (by word, trustee speech only):
  correct     = trustee words given the right name             (the 90% gate)
  wrong       = trustee words given ANOTHER trustee's name
  unnamed     = trustee words left unattributed
  false_named = non-trustee words (staff, public) given a trustee's name
  precision   = right names / all words given a trustee name
  oracle      = correct if every speaker cluster got its best possible label
                (the ceiling set by diarization alone)
Writes audio_work/match_report.json and prints a table.
"""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from pyannote.audio import Inference, Model
from pyannote.core import Segment

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "audio_work"
THRESHES = [0.35, 0.45, 0.55, 0.65]
MARGIN = 0.05
CLIP_MIN, CLIP_MAX = 4.0, 15.0
MAX_CLIPS = 40

INF = None   # loaded on first use, so name.py can import this file without the model


def _inf():
    global INF
    if INF is None:
        INF = Inference(Model.from_pretrained("pyannote/wespeaker-voxceleb-resnet34-LM"), window="whole")
        if torch.backends.mps.is_available():
            INF.to(torch.device("mps"))
    return INF


def unit(v):
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    return v / (np.linalg.norm(v) + 1e-9)


def embed(wav, s, e):
    return unit(_inf().crop(str(wav), Segment(s, e)))


def key_runs(key, gap=0.8):
    """Contiguous runs of one speaker in the answer key: [start, end, speaker]."""
    runs = []
    for s, e, spk in key:
        if runs and runs[-1][2] == spk and s - runs[-1][1] <= gap:
            runs[-1][1] = e
        else:
            runs.append([s, e, spk])
    return runs


def load(d):
    key = json.loads((WORK / f"{d}.key.json").read_text())["words"]
    diar = json.loads((WORK / f"{d}.diar.json").read_text())["turns"]
    return key, diar


def profiles(train):
    clips = defaultdict(list)
    for d in train:
        key, _ = load(d)
        runs = [r for r in key_runs(key) if not r[2].startswith("OTHER:") and r[1] - r[0] >= CLIP_MIN]
        per = defaultdict(list)
        for s, e, spk in runs:
            per[spk].append((s, min(e, s + CLIP_MAX)))
        for spk, rs in per.items():
            rs.sort(key=lambda r: -(r[1] - r[0]))
            for s, e in rs[:MAX_CLIPS]:
                clips[spk].append(embed(WORK / f"{d}.wav", s, e))
    return {spk: unit(np.mean(v, axis=0)) for spk, v in clips.items() if len(v) >= 3}, \
           {spk: len(v) for spk, v in clips.items()}


GAP = 1.0   # a word in a short gap between turns goes to the nearer turn


def turn_at(diar, t):
    """Speaker of the turn containing t; else of the nearest turn within GAP s."""
    import bisect
    starts = turn_at.cache.get(id(diar))
    if starts is None:
        starts = turn_at.cache[id(diar)] = [x[0] for x in diar]
    i = bisect.bisect_right(starts, t) - 1
    if i >= 0 and diar[i][0] <= t < diar[i][1]:
        return diar[i][2]
    best, dist = None, GAP
    for j in (i, i + 1):
        if 0 <= j < len(diar):
            d = min(abs(t - diar[j][0]), abs(t - diar[j][1]))
            if d <= dist:
                best, dist = diar[j][2], d
    return best


turn_at.cache = {}


def evaluate(test, train):
    prof, nclips = profiles(train)
    key, diar = load(test)
    wav = WORK / f"{test}.wav"
    # cluster centroids from each cluster's longest turns
    by = defaultdict(list)
    for s, e, spk in diar:
        if e - s >= 2.0:
            by[spk].append((s, e))
    cent = {}
    for spk, ts in by.items():
        ts.sort(key=lambda r: -(r[1] - r[0]))
        cent[spk] = unit(np.mean([embed(wav, s, min(e, s + CLIP_MAX)) for s, e in ts[:MAX_CLIPS]], axis=0))
    sims = {c: {t: float(cent[c] @ p) for t, p in prof.items()} for c in cent}

    # truth per word, cluster per word
    words = [(s, e, spk, turn_at(diar, (s + e) / 2)) for s, e, spk in key]
    # oracle: each cluster -> its majority key label
    comp = defaultdict(Counter)
    for _, _, truth, c in words:
        if c:
            comp[c]["OTHER" if truth.startswith("OTHER:") else truth] += 1
    oracle_map = {c: cnt.most_common(1)[0][0] for c, cnt in comp.items()}

    results = {}
    for th in THRESHES:
        name = {}
        for c, row in sims.items():
            ranked = sorted(row.items(), key=lambda x: -x[1])
            if ranked and ranked[0][1] >= th and (len(ranked) < 2 or ranked[0][1] - ranked[1][1] >= MARGIN):
                name[c] = ranked[0][0]
        results[th] = score(words, name)
    results["oracle"] = score(words, {c: t for c, t in oracle_map.items() if t != "OTHER"})
    return {"test": test, "train": train, "enroll_clips": nclips,
            "clusters": {c: {"sims": {t: round(v, 3) for t, v in sims[c].items()},
                             "truth_mix": dict(comp[c].most_common(4))} for c in sims},
            "results": {str(k): v for k, v in results.items()}}


def score(words, name):
    n_tr = correct = wrong = unnamed = false_named = named = 0
    per = defaultdict(Counter)
    for _, _, truth, c in words:
        pred = name.get(c)
        is_tr = not truth.startswith("OTHER:")
        if pred:
            named += 1
        if is_tr:
            n_tr += 1
            if pred == truth: correct += 1; per[truth]["correct"] += 1
            elif pred: wrong += 1; per[truth]["wrong"] += 1
            else: unnamed += 1; per[truth]["unnamed"] += 1
        elif pred:
            false_named += 1
    pct = lambda x, n: round(100 * x / n, 1) if n else None
    return {"trustee_words": n_tr, "correct": pct(correct, n_tr), "wrong": pct(wrong, n_tr),
            "unnamed": pct(unnamed, n_tr), "false_named_words": false_named,
            "precision": pct(correct, named),
            "per_trustee": {t: {k: pct(v, sum(c.values())) for k, v in c.items()} for t, c in per.items()}}


def main(dates):
    reports = []
    for test in dates:
        train = [d for d in dates if d != test]
        r = evaluate(test, train)
        reports.append(r)
        print(f"\n== {test}  (profiles from {', '.join(train)}; clips {r['enroll_clips']})")
        for k, v in r["results"].items():
            print(f"  thresh {k:>6}: correct {v['correct']}%  wrong {v['wrong']}%  unnamed {v['unnamed']}%  "
                  f"precision {v['precision']}%  false-named {v['false_named_words']} words")
    (WORK / "match_report.json").write_text(json.dumps(reports, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])

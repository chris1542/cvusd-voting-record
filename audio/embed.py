#!/usr/bin/env python3
"""
Phase 4, step 5: save the voice embeddings a meeting needs, so its audio can be deleted.

    .venv/bin/python audio/embed.py 20250909 20251007

match.py (the pilot) read the wav every time it scored. The full archive is too big
to keep every wav, so this computes, once per meeting, exactly what match.py computed
(same model, same clip rules, same code: it imports match.py's functions):
  - clusters:  each pyannote speaker's centroid, from its longest turns (>= 2 s, up
               to 40 turns, each cut to 15 s)
  - enroll:    if the meeting has an answer key, one embedding per trustee clip
               (runs of one trustee speaking 4-15 s, up to 40 longest per trustee).
               These build the voice profiles used for OTHER meetings.
Writes audio_work/<name>.emb.json. Naming and scoring then need no audio (name.py).
"""
import json, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import match as M      # loads the WeSpeaker model on import

WORK = M.WORK


def main(names):
    for d in names:
        out = WORK / f"{d}.emb.json"
        if out.exists():
            print(f"{d}: already embedded"); continue
        wav = WORK / f"{d}.wav"
        diar = json.loads((WORK / f"{d}.diar.json").read_text())["turns"]
        by = defaultdict(list)
        for s, e, spk in diar:
            if e - s >= 2.0:
                by[spk].append((s, e))
        clusters = {}
        for spk, ts in by.items():
            ts.sort(key=lambda r: -(r[1] - r[0]))
            v = M.unit(sum(M.embed(wav, s, min(e, s + M.CLIP_MAX)) for s, e in ts[:M.MAX_CLIPS]) / len(ts[:M.MAX_CLIPS]))
            clusters[spk] = [round(float(x), 6) for x in v]

        enroll = []
        kf = WORK / f"{d}.key.json"
        if kf.exists():
            key = json.loads(kf.read_text())["words"]
            runs = [r for r in M.key_runs(key) if not r[2].startswith("OTHER:") and r[1] - r[0] >= M.CLIP_MIN]
            per = defaultdict(list)
            for s, e, spk in runs:
                per[spk].append((s, min(e, s + M.CLIP_MAX)))
            for spk, rs in per.items():
                rs.sort(key=lambda r: -(r[1] - r[0]))
                for s, e in rs[:M.MAX_CLIPS]:
                    enroll.append({"speaker": spk, "s": s, "e": e,
                                   "v": [round(float(x), 6) for x in M.embed(wav, s, e)]})
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps({"model": "pyannote/wespeaker-voxceleb-resnet34-LM",
                                   "clusters": clusters, "enroll": enroll}))
        tmp.rename(out)
        print(f"{d}: {len(clusters)} clusters, {len(enroll)} enrollment clips", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])

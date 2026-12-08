#!/usr/bin/env python3
"""
Phase 3 pilot, step 2: who spoke when (pyannote speaker-diarization-community-1).

    .venv/bin/python audio/diarize.py 20250909 20251007 20241217

Reads audio_work/<date>.wav, writes audio_work/<date>.diar.json:
  {"turns": [[start, end, "SPEAKER_00"], ...]}   (exclusive: one speaker at a time)
Speaker labels are anonymous clusters; matching them to trustees is match.py's job.
Needs a Hugging Face login with the model's terms accepted (see CLAUDE.md, Phase 3).
"""
import json, sys, time
from pathlib import Path

import torch
from pyannote.audio import Pipeline

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "audio_work"


def main(dates):
    pipe = Pipeline.from_pretrained("pyannote/speaker-diarization-community-1")
    if torch.backends.mps.is_available():
        pipe.to(torch.device("mps"))
    for d in dates:
        out = WORK / f"{d}.diar.json"
        if out.exists():
            print(f"{d}: already diarized"); continue
        t0 = time.time()
        res = pipe(str(WORK / f"{d}.wav"))
        # exclusive diarization: overlapping speech goes to the main speaker, which
        # is what lining up with transcript words needs
        ann = getattr(res, "exclusive_speaker_diarization", None) or getattr(res, "speaker_diarization", res)
        turns = [[round(s.start, 2), round(s.end, 2), spk] for s, _, spk in ann.itertracks(yield_label=True)]
        tmp = out.with_suffix(".tmp")      # write, then rename: a killed run leaves no half file
        tmp.write_text(json.dumps({"model": "pyannote/speaker-diarization-community-1", "turns": turns}))
        tmp.rename(out)
        print(f"{d}: {len(turns)} turns, {len({t[2] for t in turns})} speakers, "
              f"{(time.time()-t0)/60:.1f} min", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])

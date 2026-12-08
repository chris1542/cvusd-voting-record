#!/usr/bin/env python3
"""
Phase 3 pilot, step 1: transcribe meeting audio with Whisper large-v3 (mlx-whisper).

    .venv/bin/python audio/transcribe.py 20250909 20251007 20241217

Reads audio_work/<date>.wav (16 kHz mono, made with ffmpeg), writes
audio_work/<date>.whisper.json with segments and word timestamps. Skips a
meeting whose JSON already exists (resumable). audio_work/ is git-ignored.
"""
import json, sys, time
from pathlib import Path

import mlx_whisper

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "audio_work"
MODEL = "mlx-community/whisper-large-v3-mlx"


def main(dates):
    for d in dates:
        wav, out = WORK / f"{d}.wav", WORK / f"{d}.whisper.json"
        if out.exists():
            print(f"{d}: already transcribed"); continue
        t0 = time.time()
        r = mlx_whisper.transcribe(
            str(wav), path_or_hf_repo=MODEL, language="en", word_timestamps=True,
            # off: stops Whisper repeating a phrase for minutes after a silence
            condition_on_previous_text=False,
            # a board meeting: names and terms help spelling
            initial_prompt="Cajon Valley Union School District Governing Board meeting. "
                           "Trustees Karen Clark-Mejia, James Miller, Anthony Carnevale, "
                           "Jolyana Jirjees, Lily Schworm. Superintendent David Miyashiro.",
        )
        tmp = out.with_suffix(".tmp")      # write, then rename: a killed run leaves no half file
        tmp.write_text(json.dumps({"model": MODEL, "segments": r["segments"]}))
        tmp.rename(out)
        print(f"{d}: {len(r['segments'])} segments in {(time.time()-t0)/60:.1f} min", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])

#!/usr/bin/env python3
"""
Phase 4: run the whole recording archive through the audio pipeline, resumably.

    nohup caffeinate -is .venv/bin/python audio/run_all.py > audio_work/run.out 2>&1 &
    tail -f audio_work/progress.log          # watch progress (percent done, time left)
    .venv/bin/python audio/run_all.py --list # show the plan without running
    .venv/bin/python audio/run_all.py 20250128   # run only these meetings

For each recording (one per meeting, chosen below), in order, each stage as its own
process (same memory profile as the pilot; one bad file cannot stop the batch):
  1. ffmpeg -> audio_work/<name>.wav (16 kHz mono); length checked against the file
  2. transcribe.py   3. diarize.py
  4. answer_key.py   only for meetings whose minutes are near-verbatim ("transcript"
                     style in remarks.py); summary minutes give chance matches
  5. embed.py        voice embeddings, so the audio can go
  6. delete the wav  (the three pilot wavs are kept)
Every stage skips work whose output already exists, and outputs are written to a
temp name and renamed, so killing and restarting this is always safe.
Stops before a new wav if free disk space is under 5 GB.
After the batch: .venv/bin/python audio/name.py  (names speakers, scores keyed meetings)

<name> is the BoardDocs meeting date (YYYYMMDD), or the file's date if no minutes.
audio_work/manifest.json records name -> source file -> meeting ids, because word
timestamps are only valid for that exact file.
"""
import json, shutil, subprocess, sys, time, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "audio_work"
REC = ROOT / "board meeting"
PY = str(ROOT / ".venv" / "bin" / "python")
LOG = WORK / "progress.log"
MIN_FREE_GB = 5
KEEP_WAV = {"20250909", "20251007", "20241217"}     # pilot: kept for re-checks

# Recordings that are not "primary" in data/recordings.json but are the best (or only)
# full recording of their meeting. Reasons are in recordings.json's notes.
EXTRA = {
    "CVUSD_BM_2023 11 14.mp4": "regular meeting and workshop of 11/14/23; no primary file",
    "CVUSD_BM_2023 08 13 2024.mp4": "8/13/24, longer of two versions; which was published is unknown",
    "CVUSD_BM_20241008.mov": "10/8/24 regular meeting; which version was published is unknown",
    "CVUSD_BM_2026_0804.mp4": "no BoardDocs minutes (none after 7/23/26)",
    "CVUSD_BM_2026 0908_v1.mp4": "no BoardDocs minutes; longer of two 9/8/26 versions",
    "CVUSD_BM_2026 0922.mp4": "no BoardDocs minutes",
    "CVUSD_BM_2026 1013.mp4": "no BoardDocs minutes",
    "CVUSD_BM_2026 1110.mp4": "no BoardDocs minutes",
}


def transcript_meetings():
    t = (ROOT / "docs" / "remarks.js").read_text()
    m = json.loads(t[t.index("=") + 1:].rstrip().rstrip(";"))["meetings"]
    return {mid for mid, v in m.items() if isinstance(v, dict) and v.get("style") == "transcript"}


def plan():
    files = json.loads((ROOT / "data" / "recordings.json").read_text())["files"]
    trans = transcript_meetings()
    jobs = []
    for f in files:
        if not (f["primary"] or f["file"] in EXTRA):
            continue
        name = f["meetings"][0][:8] if f["meetings"] else f["file_date"].replace("-", "")
        key_id = next((i for i in f["meeting_ids"] if i in trans), None)
        jobs.append({"name": name, "file": f["file"], "duration_s": f["duration_s"],
                     "meeting_ids": f["meeting_ids"], "meetings": f["meetings"],
                     "key_id": key_id, "note": EXTRA.get(f["file"], "")})
    names = [j["name"] for j in jobs]
    assert len(names) == len(set(names)), "two recordings map to one name"
    # order: keyed meetings first (they build voice profiles and get scored), then the
    # rest with minutes (newest first), then recordings with no minutes at all
    group = lambda j: 0 if j["key_id"] else 1 if j["meeting_ids"] else 2
    jobs.sort(key=lambda j: (group(j), -int(j["name"]) if group(j) == 1 else int(j["name"])))
    return jobs


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M')}  {msg}"
    print(line, flush=True)
    with LOG.open("a") as fh:
        fh.write(line + "\n")


def done(j):
    return (WORK / f"{j['name']}.emb.json").exists()


def stage(args, label, name):
    t0 = time.time()
    r = subprocess.run([PY, *args], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        tail = "\n".join((r.stderr or r.stdout).strip().splitlines()[-6:])
        raise RuntimeError(f"{label} failed:\n{tail}")
    return time.time() - t0


def make_wav(j):
    wav = WORK / f"{j['name']}.wav"
    if wav.exists():
        return wav
    free = shutil.disk_usage(WORK).free / 1e9
    if free < MIN_FREE_GB:
        raise SystemExit(f"stopping: only {free:.1f} GB free")
    tmp = WORK / f"{j['name']}.tmp.wav"
    r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(REC / j["file"]),
                        "-vn", "-ac", "1", "-ar", "16000", str(tmp)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr.strip()[-400:])
    with wave.open(str(tmp)) as w:
        secs = w.getnframes() / w.getframerate()
    if abs(secs - j["duration_s"]) > max(5, 0.01 * j["duration_s"]):
        tmp.unlink()
        raise RuntimeError(f"wav is {secs:.0f} s, file is {j['duration_s']} s")
    tmp.rename(wav)
    return wav


def hms(sec):
    h, m = divmod(int(sec) // 60, 60)
    return f"{h} h {m:02d} min"


def main():
    WORK.mkdir(exist_ok=True)
    jobs = plan()
    (WORK / "manifest.json").write_text(json.dumps(jobs, indent=1))
    if "--list" in sys.argv:
        for j in jobs:
            print(f"{'done' if done(j) else '    '} {j['name']} {j['duration_s']/3600:4.1f} h "
                  f"{'key ' if j['key_id'] else '    '}{j['file']}  {j['note']}")
        print(f"{len(jobs)} recordings, {sum(j['duration_s'] for j in jobs)/3600:.1f} h; "
              f"{sum(j['duration_s'] for j in jobs if not done(j))/3600:.1f} h to do")
        return
    only = [a for a in sys.argv[1:] if not a.startswith("--")]     # e.g. a test on one meeting
    todo = [j for j in jobs if not done(j) and (not only or j["name"] in only)]
    total = sum(j["duration_s"] for j in todo)
    log(f"START: {len(todo)} of {len(jobs)} recordings to do, {total/3600:.1f} h of audio")
    t_start, audio_done, failed = time.time(), 0, []
    for n, j in enumerate(todo, 1):
        d = j["name"]
        log(f"[{n}/{len(todo)}] {d}  {j['duration_s']/3600:.1f} h  {j['file']}")
        try:
            t = time.time()
            make_wav(j)
            stage(["audio/transcribe.py", d], "transcribe", d)
            stage(["audio/diarize.py", d], "diarize", d)
            if j["key_id"]:
                stage(["audio/answer_key.py", f"{d}={j['key_id']}"], "answer key", d)
            stage(["audio/embed.py", d], "embed", d)
            if d not in KEEP_WAV:
                (WORK / f"{d}.wav").unlink(missing_ok=True)
            audio_done += j["duration_s"]
            rate = audio_done / (time.time() - t_start)          # audio s per wall s
            left = (total - audio_done) / rate
            log(f"    done in {hms(time.time() - t)}.  Overall {100*audio_done/total:.0f}% "
                f"({audio_done/3600:.1f} of {total/3600:.1f} h).  About {hms(left)} left.")
        except SystemExit as e:
            log(f"    {e}"); break
        except Exception as e:
            failed.append(d)
            log(f"    FAILED, skipping: {e}")
    log(f"FINISHED. {len(todo) - len(failed)} done, {len(failed)} failed {failed or ''}. "
        f"Next: .venv/bin/python audio/name.py")


if __name__ == "__main__":
    main()

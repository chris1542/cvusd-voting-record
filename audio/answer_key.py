#!/usr/bin/env python3
"""
Phase 3 pilot, step 3: the answer key. Labels Whisper's words with the speaker the
near-verbatim minutes give them, by aligning the two texts word by word.

    .venv/bin/python audio/answer_key.py 20250909
    .venv/bin/python audio/answer_key.py 20250114=DC3R6S6C6F3C   # name=BoardDocs id

With "name=id", the minutes of exactly that meeting are used (the batch run does this;
the recording name is the meeting's BoardDocs date). Without an id, every meeting on
that date is tried and the one with the most speech is kept (the pilot did this).

The 2024-2025 minutes are an automatic transcript with speaker names
("Lily Schworm commented ..."). Their words closely match Whisper's, so a sequence
alignment carries each minutes speaker onto the timed Whisper words. Only words in
long agreeing runs are kept, so a stray match can't label audio.

Writes audio_work/<date>.key.json:
  {"words": [[start, end, speaker], ...], "speakers": {...}, "coverage": ...}
speaker = a trustee's canonical name, or "OTHER:<name as written>" for anyone else.
Caveat: the minutes' own speaker names came from an automatic transcript and can be
wrong; this key is the best available check, not perfect truth.
"""
import glob, json, re, sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import boarddocs as B
import remarks as R

WORK = ROOT / "audio_work"
MIN_RUN = 4          # keep only aligned runs of at least this many words
VERB_RE = re.compile(r"^.*?\b(?:commented|said|stated|asked|added|responded|replied|continued|noted)\b[,.:]?\s*", re.I)


def norm(tok):
    return re.sub(r"[^a-z0-9]", "", tok.lower().replace("’", "'"))


def minutes_lines(date, mid=None):
    """(speaker, spoken text) for every 'Name commented ...' line, in order."""
    f = glob.glob(str(ROOT / "data" / "minutes" / f"{date}_{mid or '*'}.html"))
    best = None
    for p in f:        # a date can have several meetings; take the one with most speech
        lines, _ = B.html_to_lines(Path(p).read_text())
        out = []
        for l in lines:
            t = l["text"]
            t = re.sub(r"^Speaker Card:[^–\-]*[–\-]\s*", "", t)       # "Speaker Card: X – X commented ..."
            spk = R.speaker_of(t)
            if spk in (None, "SKIP"):
                continue
            m = VERB_RE.match(t)
            if not m:
                continue
            if spk in ("OTHER", "AMBIGUOUS"):
                spk = "OTHER:" + re.sub(r"\s+", " ", t[:m.start(0) + len(m.group(0))]).split(" commented")[0][:40]
            out.append((spk, t[m.end():]))
        if best is None or len(out) > len(best):
            best = out
    return best or []


def main(dates):
    for arg in dates:
        d, _, mid = arg.partition("=")
        segs = json.loads((WORK / f"{d}.whisper.json").read_text())["segments"]
        words = [(w["start"], w["end"], norm(w["word"])) for s in segs for w in s.get("words", [])]
        words = [w for w in words if w[2]]
        mins = minutes_lines(d, mid or None)
        mtoks, mspk = [], []
        for spk, text in mins:
            for tok in text.split():
                n = norm(tok)
                if n:
                    mtoks.append(n); mspk.append(spk)
        sm = SequenceMatcher(None, mtoks, [w[2] for w in words], autojunk=False)
        key = []
        for a, b, size in sm.get_matching_blocks():
            if size < MIN_RUN:
                continue
            for k in range(size):
                s, e, _ = words[b + k]
                key.append([round(s, 2), round(e, 2), mspk[a + k]])
        trustee_words = sum(1 for _, _, s in key if not s.startswith("OTHER:"))
        by = {}
        for _, _, s in key:
            k = s if not s.startswith("OTHER:") else "OTHER"
            by[k] = by.get(k, 0) + 1
        out = {"date": d, "meeting_id": mid or None, "minutes_lines": len(mins), "minutes_words": len(mtoks),
               "whisper_words": len(words), "aligned_words": len(key),
               "coverage_of_minutes": round(len(key) / max(1, len(mtoks)), 3),
               "speakers": dict(sorted(by.items(), key=lambda x: -x[1])), "words": key}
        tmp = WORK / f"{d}.key.tmp"
        tmp.write_text(json.dumps(out))
        tmp.rename(WORK / f"{d}.key.json")
        print(f"{d}: {len(mins)} minutes lines, {len(mtoks)} words; aligned {len(key)} "
              f"({out['coverage_of_minutes']:.0%}); trustee words {trustee_words}; {out['speakers']}")


if __name__ == "__main__":
    main(sys.argv[1:])

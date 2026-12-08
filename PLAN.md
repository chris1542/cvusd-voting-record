# Project Plan: Full Trustee Profiles

Goal: grow the voting-record site into a full profile of each trustee. Each profile
shows what they voted, who they vote with, and what they said, with every quote
linked to the exact second in the meeting video so a voter can check it.

## Starting point (what we already have)

- 3,557 parsed votes from 299 meetings (2014 to 2026), each with a video timestamp.
- **Voting agreement is already computable from this data.** First pass, current
  board, split votes only:

  | Pair | Agree | Votes |
  |---|---|---|
  | Karen & James | 80% | 258 |
  | Karen & Jolyana | 79% | 112 |
  | James & Jolyana | 79% | 98 |
  | Anthony & Lily | 56% | 77 |
  | Jolyana & Lily | 44% | 70 |
  | Karen & Lily | 43% | 82 |
  | Anthony & Jolyana | 37% | 107 |
  | James & Lily | 35% | 77 |
  | Karen & Anthony | 23% | 122 |
  | James & Anthony | 16% | 107 |

  This shows a clear bloc (Karen, James, Jolyana) and a second group (Anthony, Lily).
- **The minutes already attribute comments.** The cached minutes contain about 3,800
  lines such as "Anthony Carnevale commented ...". The 2024 and 2025 minutes are close
  to verbatim. This gives attributed text with no audio work, and it gives ground truth
  to test the audio pipeline against.

## A correction on tools

ffmpeg is needed, but it only converts the video to audio. Attributing speech needs
three more steps:

| Step | Question it answers | Tool |
|---|---|---|
| 1. Extract audio | — | **ffmpeg** (mp4 to 16 kHz mono) |
| 2. Transcribe | What was said, and when? | **Whisper** (`mlx-whisper` or `whisper.cpp`, fast on Apple Silicon) |
| 3. Diarize | When does the speaker change? (gives "Speaker 1, 2, 3") | **pyannote.audio** (free Hugging Face token) |
| 4. Identify | Which speaker is which trustee? | Voice embeddings (pyannote or SpeechBrain ECAPA) compared to sample clips of each trustee |

WhisperX bundles steps 2 to 4 into one package and is a good choice if it installs
cleanly.

## Where the audio work runs

**The M3 Pro laptop (36 GB RAM)**, which already holds all the mp4s. The M1 Mac mini
(8 GB) is too small for this and would need the videos copied over.

- About 300 meetings at about 3 hours each is roughly **900 to 1,000 hours of audio.**
- Transcription with `mlx-whisper` on an M3 Pro: roughly 20 to 40 times faster than
  real time. Estimated **8 to 15 hours for the current-board era** (about 300 audio
  hours), or **1 to 2 days for the full archive**, run in the background.
- Diarization (pyannote) adds a few minutes per meeting.
- 36 GB fits the most accurate model, `large-v3`, so there is no need to drop to a
  smaller model.
- Disk: still process one meeting at a time and delete the extracted audio after. Keep
  only the transcript JSON (about 1 MB per meeting).
- Cost: free. A paid cloud speech API is no longer worth it.

**How the two machines split the work:** the laptop runs the audio pipeline and
commits the small transcript files to the GitHub repo. Everything else (parsing,
site building, publishing) can run on either machine from the same repo.

## Phases

### Phase 0: Inventory (half a day)
- Map each mp4 file to its meeting (date and BoardDocs ID). Use filenames and
  durations, and check against the YouTube IDs already in `data.json`.
- Decide scope: full archive, or current-board era (Dec 2022 to now, about 90 meetings).
  **Recommendation: start with the current-board era.** Voters are choosing among these
  trustees, and it cuts the work by about 70%.
- Decide local or cloud processing.

### Phase 1: Voting relationships (1 to 2 days, no audio)
- Agreement matrix for every pair of trustees, on split votes and on all votes.
- "Votes with the majority" percentage.
- Agreement over time (by year), to show shifting alliances.
- Topic tags for each vote (budget and contracts, personnel, policy, curriculum,
  facilities, student discipline). Use keyword rules first.
- Per-trustee profile: Nay rate by topic, motions and seconds by topic.
- Site: heat-map of agreement on the home page, and a "Votes most often with" panel on
  each profile.

### Phase 2: Comments from the minutes (2 to 3 days, no audio)
- Parse every "X commented / stated / asked ..." line. Use the existing name matching.
- Attach each comment to its agenda item, and so to the vote.
- Site: under each vote, show "What trustees said (from official minutes)".
- Label these clearly as minutes paraphrase, not verbatim speech.

### Phase 3: Audio pipeline pilot (3 to 5 days)
- Install ffmpeg (`brew install ffmpeg`), mlx-whisper or whisper.cpp, and pyannote.
- Run 3 meetings from 2024 to 2025 end to end, chosen because their minutes are close
  to verbatim.
- Build voice samples for each trustee: 3 to 5 clean clips each, found by matching
  minutes lines ("Lily Schworm commented ...") to the transcript.
- Measure accuracy against the minutes. **Go or no-go gate: at least 90% of trustee
  speech correctly attributed.** If it falls short, adjust thresholds or add samples
  before scaling up.

### Phase 4: Scale up (overnight for the current era; 1 to 2 days for everything)
- Batch script: resumable, one meeting at a time, deletes audio after each, logs
  failures. Same caching pattern as `boarddocs.py`.
- Only trustee speech is published. Everyone else is tagged "staff" or "public".

### Phase 5: Link speech to votes and build profiles (3 to 5 days)
- Assign speech to an agenda item using the video timestamps already in the data:
  speech between item A's timestamp and the next item's belongs to item A.
- Profile page: stats, agreement panel, topic breakdown, a searchable list of
  statements, and for each vote, "What they said before voting".
- Keep transcripts in separate per-meeting files that load on demand.
  `data.js` is already 2.6 MB and should not grow much.

### Phase 6: Quality check and publish (2 to 3 days)
- Spot-check about 50 random quotes against the video.
- Add a methodology page: sources, how attribution works, known error rate.
- Add a "Report an error" link on each quote (a GitHub issue or form).

## Later track A: Planning tool (internal, for administrators)

Owner decisions (Dec 2026):
- **Separate internal tool**, not part of the public voter site. Never deployed from
  `docs/` (GitHub Pages publishes everything there).
- **Users:** superintendent, cabinet and administrators. Whether trustees also see it
  is the superintendent's call.
- **Cite, never characterize.** It shows what each trustee voted and said, with links
  to the video second and the minutes. No "persuadable" scores, no summaries of what
  someone "meant", no predictions about individuals.
- **Public record only.** Votes, minutes and public meeting speech. Never closed
  session or anything inferred from it.
- **Interactive search page.** The user describes an item ("here is what I need
  passed"); the page shows related past votes (how each trustee voted; split, tabled
  or amended outcomes with motion wording) and each trustee's own public remarks on
  similar topics, each with its source link.
- **An AI API may be used** for matching by meaning (e.g. "outdoor education" finds
  the YMCA vote). Run a small local server so the API key stays on the machine and is
  never in the repo or the page. Note: a described item may be a non-public draft;
  use an API account whose terms exclude training on inputs.
- Data: `docs/data.json` (votes), `docs/remarks.js` (minutes remarks), and audio
  transcripts once Phases 3-5 produce them.

## Later track B: Other districts (onboarding)

Owner direction: explore open-sourcing / packaging this later, run from a personal
device. Platform scope is undecided (BoardDocs-first reuses the most).
Draft onboarding flow for a superintendent or cabinet:
1. Paste the minutes link. Detect the platform (BoardDocs, Simbli/eBoard, Diligent
   Community, Granicus/Legistar, eSCRIBE, PDFs) and the governing-board committee.
   One adapter per platform; BoardDocs exists.
2. Confirm the roster: proposed trustees, name variants, terms, trustee areas.
3. Accuracy check before publishing: about 15 parsed votes (including split, tabled,
   roll-call) shown beside the minutes text for the clerk to mark right or wrong.
4. Paste the YouTube channel link. Public listing (title, date, length) matches
   videos to meetings and gives meeting-level video links with no download.
   Transcripts and speaker names need audio or captions from the channel OWNER:
   Google Takeout / YouTube Studio download, or owner sign-in for captions. Do not
   build in scraping of public YouTube audio (against YouTube's terms).
5. Voice samples: automatic from transcript-style minutes when available, otherwise a
   short manual tagging screen.
6. Publish; update after each meeting with one command or a schedule.
Keep the code district-neutral as Phases 3-5 are built (no hard-coded names or IDs
outside config) so this stays possible.

## Accuracy and fairness (this matters on an election site)

- **Every quote links to its exact second of video.** Voters can check anything.
- Show quotes only above a confidence threshold. Leave uncertain segments unattributed
  rather than guess.
- Label all auto-transcribed text as automatic, with possible errors.
- Treat every trustee the same way: same metrics, same presentation, no summarizing
  or characterizing what they "really meant".
- **Do not publish what members of the public say during public comment.** They are
  private individuals. Transcribe trustees only.
- Keep the raw transcripts private in the repo's `data/` folder (or out of git), and
  publish only the trustee excerpts.

## Decisions needed

1. How are the mp4 files on the laptop named (dates, YouTube titles, something else)?
2. Scope: current-board era first (recommended), or the full archive? On the M3 Pro
   the full archive is only 1 to 2 days of background processing, so it is a real
   option.
3. ~~Local or cloud~~ Decided: local, on the M3 Pro laptop.

## Rough timeline

| Phase | Effort | Needs audio? |
|---|---|---|
| 0. Inventory | half a day | no |
| 1. Voting relationships | 1 to 2 days | no |
| 2. Comments from minutes | 2 to 3 days | no |
| 3. Audio pilot | 3 to 5 days | yes |
| 4. Scale up | overnight to 2 days | yes |
| 5. Link and build profiles | 3 to 5 days | — |
| 6. Quality check and publish | 2 to 3 days | — |

# ReplayCaster

**AI-generated dual-caster commentary for League of Legends replays.**

ReplayCaster turns any completed LoL match into a narrated broadcast: fetch the timeline from Riot's API, score and cluster events, generate a dual-caster script (energetic play-by-play + analytical color) with an LLM, render two TTS voices, and overlay the commentary onto either an animated minimap or actual captured replay footage.

Built as a CS 153 project by Joshua Hsieh. Demo: `demo.mp4` (5 min) and `demo.srt` in the repo root.

---

## Problem & Insight

**The problem.** Pro broadcasts have CaptainFlowers and Caedrel making every fight legible; your `.rofl` has the sound of your fan. Riot ships an in-client replay tool but no commentary, and amateur leagues, scrim VODs, and watch-parties have no scalable way to get broadcast-style narration over their own games.

**Why it matters.** Commentary is what makes esports watchable. Someone who has never played the game can follow an LCS broadcast because casters tell them where to look and why it matters. Without casters the same fight is twenty seconds of clicking and flashing lights. If amateur League could be cast at the click of a button, the floor of "watchable esports content" drops dramatically.

**The bet & insight.** That LLMs can now produce commentary that is (a) grounded in a real game timeline, (b) emotionally calibrated to what's on screen, and (c) tight enough on timing to read like a real broadcast. The naive design — "summarize the match, have the LLM write a script" — drifts off the timeline and hallucinates events. ReplayCaster instead treats commentary as a **real-time alignment problem**: events are clustered by proximity, each cluster gets a word budget derived from how long the camera will stay on it, and play-by-play lines are **snapped** to event timestamps after generation so audio mixing can never drift them out of sync.

---

## What It Does

```
Riot Match ID  →  Match-v5 API  →  Event Scoring  →  Cluster + Window
                                                            ↓
   Composited MP4  ←  FFmpeg  ←  TTS (2 voices)  ←  LLM Commentary
                          ↑
         (animated minimap  OR  captured replay footage  OR  any existing recording)
```

Three modes, all producing MP4 + SRT:

1. **Minimap mode** — `replaycaster cast NA1_xxx` renders a top-down animation of champions, objectives, and a scoreboard. No League client needed.
2. **Replay-capture mode** — `python scripts/make_demo.py NA1_xxx` launches the replay via the LCU API, screen-records the game window, and overlays AI commentary. Used for the demo.
3. **Overlay-on-existing-video** — call `run_windowed_pipeline(..., video_path=...)` directly with any MP4 you already have. No League client needed.

Pipeline split: only screen capture + live-client polling require League running. Everything else (Riot API, LLM, TTS, mixing, FFmpeg overlay) is independent.

---

## Setup & Usage

```bash
# Requires Python 3.11+ and FFmpeg (brew install ffmpeg-full on Mac for libass)
make install                    # editable install + dev deps
make fetch-assets               # champion icons + minimap art (one-time)
cp .env.example .env            # add RIOT_API_KEY + OPENROUTER_API_KEY

# Minimap mode
replaycaster cast NA1_4953479763 --region americas -o game.mp4

# Replay-capture mode (5-min window, requires League client open)
python scripts/make_demo.py NA1_5572058525 --duration-s 300 -o demo.mp4

# Overlay onto a pre-existing recording
python -c "
import asyncio; from dotenv import load_dotenv; load_dotenv()
from replaycaster.pipeline import run_windowed_pipeline
asyncio.run(run_windowed_pipeline(
    match_id='NA1_5572058525', region='americas',
    video_path='my_recording.mp4',
    start_game_time_ms=1976*1000, window_duration_ms=300*1000,
    output_path='demo.mp4'))"
```

Constraints for a pre-existing recording: (1) match still in Riot's retention window, (2) you know the game-time the video starts at, (3) recording is at 1× game speed.

---

## Execution & Technical Work

~5,000 lines of Python across 9 modules. No fork; no off-the-shelf "narrate this video" library. Five non-obvious pieces:

### 1. Event scoring + clustering (`analysis/`)
Riot's timeline is a flat stream with no notion of importance. Events are scored 0–100 (pentakill 100, baron 85, dragon 60, solo kill 50, tower 45, plate 10). Multi-kill detection uses Riot's own `multiKillLength` field with a 10s grouping fallback. Plates (score 10) are filtered from the LLM input — the replay camera doesn't follow them.

### 2. Windowed pipeline w/ cluster compression (`pipeline.py`)
The naive design — one LLM call per segment — produces lines that finish reading 4s after the camera has moved on. `run_windowed_pipeline` treats a fixed N-second window as a single broadcast stretch:
- Clusters events within 3s of each other (the audio length of a 7-word PBP line at edge-tts +12% rate).
- Word budget per cluster: `max_words = (span + 2.0) * 2.5`.
- LLM produces one compressed staccato PBP line per cluster naming every champion/objective.
- **Snaps** PBP lines to actual event timestamps so the mixer cannot drift them.

### 3. Anti-hallucination prompts (`narration/prompts.py`)
Most-violated failure: hallucinated game state ("Red is at Blue's nexus" when Blue was sieging Red). Fixes:
- Running tally `[state after: ...]` injected after every event for dragon/baron/inhib/tower counts.
- Explicit `DRAGON SOUL STATUS` line distinguishing "soul point" (3 drakes) from "has soul" (4 drakes).
- Building events labeled `"Blue attacks Red's base — ... PBP must say: 'Blue [verb] Red's tower!' (NEVER swap teams)"`.
- Hard rule: no map-position claims without a supporting event in the last 20s.

### 4. Anchor-preserving audio mixer (`tts/mixer.py`)
After TTS, overlapping audio clips must resolve. Event-locked PBP lines are marked **anchored**; the resolver reflows surrounding color (push earlier, push to after-anchor, drop) but anchored lines never move and are never dropped. This keeps "Red secures Baron!" landing on the frame the baron health hits zero, even when the LLM produced a too-long color line before it. Non-anchored conflicts always drop (silent omission) rather than trim (mid-sentence audio fade), eliminating audible cutoffs.

### 5. Multi-Space screen capture (`replay/`)
The demo overlays on real replay footage. Required:
- **LCU client** (`replay/lcu.py`) — finds the lockfile, authenticates against the local HTTPS API, downloads + launches the replay.
- **Three-fallback capture** (`replay/capture.py`) — FFmpeg avfoundation at native 30fps when the window is on the current Space, Core Graphics frame-by-frame at 10fps when on another Space, full-screen avfoundation as last resort.
- **Multi-display detection** — uses `CGGetOnlineDisplayList` + `CGDisplayBounds` to find which physical display the League window is on (handles multi-monitor and negative coordinates), computes physical-pixel crop bounds using the display's backing scale factor (2× on Retina).
- **Sync verification** — polls `liveclientdata` on `127.0.0.1:2999`; warns if replay speed drifts >15% from 1×.

### Iteration

Six weeks of work. Major direction changes visible in the repo:
- **Bark TTS → edge-tts as default** — Bark sounded better but needed GPU, took 60s+/line, and crashed on long inputs. Edge-tts runs on CPU, free, ~0.5s/line. Bark kept as opt-in.
- **Cloudflare Workers AI → OpenRouter (Llama 3.3 70B) → OpenRouter (Claude Sonnet 4)** — Workers AI was rate-limited and frequently returned non-JSON. Llama 3.3 70B on OpenRouter was the first stable choice and is what the demo video was recorded with (cheap, ~$0.005/call). Switched the default to Claude Sonnet 4 later when tightening anti-hallucination — Sonnet follows the "no map-position claims without supporting event" rules more strictly. Both are first-class: set `OPENROUTER_MODEL` in `.env` to flip.
- **Segment-by-segment → windowed pipeline** — segments drifted across cuts. Window + cluster + snap-to-event is what made the demo watchable.
- **Naive prompts → state-tracking prompts** — early demos confidently claimed Red had Baron 7 minutes after it expired. The `[state after]` tallies + anti-hallucination section came from watching ~30 failure cases.

---

## Evaluation & Evidence

### Unit tests
`tests/test_events.py` + `tests/test_segments.py` cover event scoring (first-blood, multi-kill via Riot's field, elder vs regular dragon, role tags) and segment clustering (phase, gap threshold). Run with `make test`. HTTP-bound code uses `respx` mocks so Riot calls aren't hit.

### Pronunciation audit harness
LLM names mean nothing if TTS says "Hwei" as "wee". Two scripts:
- `scripts/audit_pronunciations.py` — batch-renders A/B variants per champion to `audio_audit/<name>/*.mp3`. `--coverage` reports which of the 172 canonical champions have a respelling vs read natively.
- `scripts/check_pronunciation.py` — interactive y/n/replay/skip loop that auto-applies approved respellings to `_NAME_FIXES`. Used to lock in Hwei → `Hwhay`, Demacian → `Duhmahshyan`, etc.

Current state: 135/172 champions covered with broadcast respellings; the other 37 read natively (Annie, Ashe, Jinx, Lux, Vi, etc.).

### Headline artifact
`demo.mp4` (5 min, repo root): a captured League replay window with ReplayCaster commentary overlaid. `demo.srt` is the burned-in subtitle track. Event-anchor sync verified: Baron call +0.2s of actual event, Drake +0.1s, inhibitor +0.0s, nexus tower +0.4s.

### Failure-mode analysis
Observed failures and what fixed each:

| Failure | Fix |
|---|---|
| Audio bleed across event cuts | Cluster compression + word-budget caps + last-5s reserve |
| LLM drifting out of sync with events | Snap-to-event for PBP anchors after generation |
| Hallucinated dragon-soul / baron-buff state | Running `[state after: ...]` tallies in prompt |
| Hallucinated map positions ("Red is sieging" when Blue was) | "No map-position claims without a supporting event in 20s" |
| Per-line TTS too slow on Bark / GPU dependency | Default switched to edge-tts (CPU, free) |
| Replay window unrecordable across Spaces | Core Graphics frame-by-frame fallback |
| Replay scrubbing at 2× drifting timing | Warn if measured speed ratio outside [0.85, 1.15] |
| Champion mispronunciations | `_NAME_FIXES` table + interactive `check_pronunciation.py` |
| Plate calls when camera is on Baron | `score>=25` filter drops plates from LLM input |
| Anchored PBP getting dropped to fit later anchor | `min_anchor_spacing_s=3.5s` in snap + "never drop anchors" in resolver |

### Known limitations
- **No vision data.** Riot timeline doesn't expose wards/fog-of-war. Color commentary can't reference vision accurately.
- **No mid-window position interpolation.** Riot samples positions every 60s. The LLM gets snapshots — hence the "no map-position claims" rule.
- **Replay capture is macOS-only.** LCU client is cross-platform; capture uses Quartz/avfoundation.
- **English only.** Both voices are en-US.
- **Stomps are hard to make interesting.** Content limitation, not technical.

---

## Process, Integrity & AI Disclosure

**AI assistance.** Built with substantial use of Anthropic's Claude (Claude Code) as a pair programmer:
- Roughly half the code in `replaycaster/` was drafted by Claude based on my designs and then edited/debugged by me. The prompts in `narration/prompts.py` in particular went through many "Claude drafts, I run, I observe failure, I describe, Claude revises" cycles.
- **Architectural decisions were mine** — windowed vs. segment pipeline, cluster compression, snap-to-event, anchor-preserving mixer, LCU + screen-capture overlay, the failure-mode taxonomy above.
- The LLM that generates commentary **at runtime** is OpenRouter-hosted — either Llama 3.3 70B (what the demo video was recorded with, current `OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct`) or Claude Sonnet 4 (the strictness-tuned default in `config.py`). Neither is Claude Code (the pair-programming assistant); they're separate runtime models reached over OpenRouter's API.
- This README was drafted with Claude's help and edited by me.

**Third-party code & assets** (all properly attributed in code):
- [Riot Developer API](https://developer.riotgames.com/) — match data, timeline. Riot Developer terms.
- [Data Dragon](https://developer.riotgames.com/docs/lol#data-dragon) — champion icons, minimap art, canonical champion list. © Riot Games.
- [LCU / Live Client Data API](https://developer.riotgames.com/docs/lol#league-client-api) — undocumented but publicly known endpoints.
- [edge-tts](https://github.com/rany2/edge-tts) — Microsoft Edge TTS reverse-engineered client (MIT).
- [Bark](https://github.com/suno-ai/bark) — optional GPU TTS (MIT).
- [OpenRouter](https://openrouter.ai/) — LLM gateway.

No code was forked or copied from an existing "League commentary" project; none existed when I started.

**Repo.** Public at https://github.com/joshuahsieh7/lol-caster. Commit history is intentionally sparse (~6 commits) because most iteration happened on unstaged changes while I was rapidly testing; the in-tree per-iteration outputs (`test_*.mp4`, `test_*.srt`, `output.mp4`, `audio_audit/`) are the development artifacts that show progression.

**Acknowledgments.** CS 153 staff for project structure and feedback. Broadcasting style references: CaptainFlowers, Quickshot (PBP), Caedrel, Kobe (Color).

---

## Cost & Compute

| Component | Service | Cost per 30-min game |
|---|---|---|
| Match data | Riot Developer API | Free |
| LLM | OpenRouter (Llama 3.3 70B *or* Claude Sonnet 4) | ~$0.005 (Llama) / ~$0.05 (Sonnet) |
| TTS | edge-tts (Microsoft Neural) | Free |
| Pipeline + FFmpeg | Local machine | Free |

Total wall-clock for a 5-min window on an M-series MacBook: ~90s (dominated by edge-tts and the LLM call).

---

## License

MIT.

# ReplayCaster

**AI-generated dual-caster commentary for League of Legends replays.**

ReplayCaster turns any completed League of Legends match into a narrated broadcast: it fetches the match timeline from the Riot API, scores and clusters events, generates a dual-caster script (energetic play-by-play + analytical color) with an LLM, renders the two voices with TTS, and overlays the commentary onto either an animated minimap or real captured replay footage.

Built as a CS 153 project by Joshua Hsieh.

---

## Problem & Insight

**The problem.** Solo-queue and amateur League games are unwatchable in archive form. Pro broadcasts have CaptainFlowers and Caedrel making every fight feel meaningful; your `.rofl` file has the sound of your fan. Riot ships an in-client replay tool but no commentary, and there is no scalable way for amateur leagues, scrim VODs, or watch-parties to get broadcast-style narration over their own games.

**Why it matters.** Commentary is what makes esports legible. Someone who has never played the game can follow an LCS broadcast because the casters tell them where to look and why it matters. The same fight without casters is illegible — twenty seconds of clicking and flashing lights. If amateur and grassroots League could be cast at the click of a button, the floor of "watchable esports content" drops dramatically and a long tail of communities (college leagues, scrim review, content-creator vods) get a tool they don't have today.

**The bet.** That LLMs are now good enough at long-context structured generation to produce commentary that is (a) factually grounded in a real game timeline, (b) emotionally calibrated to what's actually happening on screen, and (c) tight enough on timing to read out like a real broadcast over a 5-minute window. The hard part is not "make the LLM say hype things" — it is producing audio whose words finish before the next on-screen event so a viewer doesn't hear "Baron steal!" two seconds after the camera has already panned away.

**Why this is a non-obvious approach.** The intuitive design — "summarize the match, then have the LLM write a script" — produces narration that drifts off the timeline and hallucinates events. ReplayCaster instead treats commentary as a *real-time alignment problem*: events are clustered by proximity, each cluster gets a word budget derived from how long the camera will be on it, and play-by-play lines are *snapped* to event timestamps after generation so audio mixing can never drift them out of sync with the visual.

---

## What It Does

```
Riot Match ID  →  Match-v5 API  →  Event Scoring  →  Cluster + Window
                                                            ↓
   Composited MP4  ←  FFmpeg  ←  TTS (2 voices)  ←  LLM Commentary
                          ↑
         (animated minimap  OR  real captured replay footage)
```

Three modes:

1. **Minimap mode** — `replaycaster cast NA1_xxx` renders a top-down minimap animation of champion positions, objectives, and a scoreboard overlay, and mixes the dual-caster audio over it. No League client required.
2. **Replay-overlay (with capture)** — `python scripts/make_demo.py NA1_xxx` drives the League client's in-replay LCU API, captures the replay window from your screen, and overlays AI commentary onto the actual game footage. Used for the demo video.
3. **Overlay-on-existing-video** — call `run_windowed_pipeline(..., video_path=...)` directly with any pre-existing recording you already have (your own past capture, a downloaded VOD, a friend's clip). The pipeline only uses the video file for the final composite; capture and the live-client API are skipped entirely. **No League client required.**

All three produce an MP4 + SRT subtitle track.

The pipeline splits cleanly along the League-client boundary:

| Step | Needs League client? |
|---|---|
| Fetch match events from Riot API | No (just an internet connection + match ID + API key) |
| LLM commentary generation | No (OpenRouter) |
| TTS rendering | No (edge-tts via Microsoft, or local Bark) |
| Audio mixing + subtitle SRT | No (local FFmpeg) |
| Subtitle burn-in + audio overlay onto video | No (local FFmpeg) |
| **Live screen capture of the replay** | **Yes** |
| **Game-time polling (`liveclientdata` API)** | **Yes** |

So if you already have a video file, mode 3 lets you generate commentary for it without ever opening League.

---

## Setup

### Requirements

- Python 3.11+
- FFmpeg (`brew install ffmpeg`)
- A [Riot Developer API key](https://developer.riotgames.com/)
- An [OpenRouter](https://openrouter.ai/) API key (used for LLaMA 3.3 70B inference)
- Optional, for replay-overlay mode: a macOS machine with the League of Legends client installed

### Install

```bash
git clone https://github.com/<you>/replaycaster.git
cd replaycaster
make install              # editable install + dev deps
make fetch-assets         # champion icons + minimap from Data Dragon
cp .env.example .env      # fill in RIOT_API_KEY and OPENROUTER_API_KEY
```

### Usage

```bash
# Full pipeline → minimap-animated MP4 with audio
replaycaster cast NA1_4953479763 --region americas --output game.mp4

# Skip TTS — produces a silent MP4 + commentary as .srt
replaycaster cast NA1_4953479763 --skip-tts

# Preview scored events without rendering
replaycaster events NA1_4953479763 --region americas

# Overlay commentary onto a 5-minute captured replay window (requires League client)
python scripts/make_demo.py NA1_5572058525 --duration-s 300 -o demo.mp4
```

**Overlay commentary onto an existing video** (no League client needed). If you
already have a recording of a replay — your own past capture, a downloaded
VOD, etc. — call `run_windowed_pipeline` directly with the video path. You
need to know the match ID and what game-time the recording starts at:

```python
import asyncio
from dotenv import load_dotenv; load_dotenv()
from replaycaster.pipeline import run_windowed_pipeline

asyncio.run(run_windowed_pipeline(
    match_id='NA1_5572058525',          # Riot match ID — for event data
    region='americas',
    video_path='my_recording.mp4',      # any MP4 — League not needed
    start_game_time_ms=1976 * 1000,     # game-time the video STARTS at (here, 32:56)
    window_duration_ms=300 * 1000,      # how long to render commentary for
    output_path='demo.mp4',
))
```

Three constraints for a pre-existing recording: (1) the match must still be
in Riot's retention window so the API can return its events, (2) you must
know the game-time the recording starts at, (3) the recording must be at
1× game speed.

Flags worth knowing:

| Flag | What it does |
|------|-------------|
| `--region`, `-r` | Riot routing region (`americas`, `europe`, `asia`, `sea`) |
| `--skip-tts` | Don't render audio; emit SRT only |
| `--tts-engine` | `edge` (default, CPU, free) or `bark` (GPU, optional) |
| `--duration`, `-d` | Cap rendered game minutes (0 = full game) |
| `--video` | Overlay commentary onto an existing gameplay video |
| `--capture` | Auto-capture replay from a running League client |
| `--verbose`, `-v` | Print event timeline and commentary preview |

---

## Execution & Technical Work

The repo is ~5,000 lines of Python across nine modules. Every stage is built from scratch — no caster-script template, no off-the-shelf "narrate this video" library, no fork of an existing project. The non-obvious engineering work is concentrated in five places:

### 1. Event scoring and clustering (`analysis/`)

Riot's timeline gives you a flat stream of events with no notion of importance. ReplayCaster scores each event 0–100 based on what a broadcast would actually cut to:

| Event | Score |
|---|---|
| Pentakill | 100 |
| Elder Dragon / Baron | 85–95 |
| Quadrakill, First Blood | 75–90 |
| Dragon, Triple Kill | 60–80 |
| Solo Kill, Tower | 45–50 |
| Assisted Kill | 30 |
| Turret Plate | 10 |

Multi-kill detection uses the Riot timeline's own `multiKillLength` field where available and a 10-second grouping fallback otherwise. Events then get clustered into **narrative segments** by game phase (early <14min, mid <25min, late) with a 30s gap threshold — a teamfight followed by a baron take is one beat, not three.

### 2. Window-based commentary with cluster compression (`pipeline.py`)

The naive design — one LLM call per segment — produces lines that finish reading out 4 seconds after the camera has moved on. ReplayCaster's `run_windowed_pipeline` treats a fixed N-second window as a single broadcast stretch and:

- Clusters events within 3s of each other (the audio length of a 7-word PBP line at edge-tts +12% rate).
- Computes a **word budget** for each cluster from its time span (`max_words = (span + 2.0) * 2.5`).
- Tells the LLM: for each cluster, produce *one* compressed staccato line that names every champion and objective in the cluster.
- After generation, **snaps** play-by-play lines to actual event timestamps so the mixer cannot drift them.

### 3. Anti-hallucination prompt engineering (`narration/prompts.py`)

The single most-violated LLM failure mode was hallucinating game state: "Red is at Blue's nexus" when the most recent event was Blue sieging Red. The prompt template carries a **running tally** of dragons, barons, inhibitors, and nexus-towers-destroyed that gets updated event-by-event and injected into the context as `[state after: ...]`. There are explicit, named rules — *dragon soul requires 4 dragons, not 3*; *the attacker in a siege event is who is knocking on the door*; *no map-position claims without a supporting event in the last 20 seconds* — each tied to a real failure observed in earlier iterations.

### 4. Audio mixing with anchor preservation (`tts/mixer.py`)

After TTS rendering, overlapping audio clips must be resolved. ReplayCaster marks event-locked PBP lines as **anchored**; the resolver may reflow surrounding color lines (push earlier, push later, trim audio, or drop entirely) but anchored lines never move. This is what keeps a line like "Red secures Baron!" landing on the same frame the baron health bar hits zero, even when the LLM produced a too-long color line just before it.

### 5. Real-replay capture pipeline (`replay/`)

For the demo, commentary is overlaid on actual League replay footage, not just a minimap. This required:

- An **LCU client** (`replay/lcu.py`) that finds the League lockfile, authenticates against the local HTTPS API, triggers replay download, and launches the in-client replay player.
- A **screen-capture dispatcher** (`replay/capture.py`) with three fallback paths: avfoundation at native 30fps when the window is on the current Space, Core Graphics frame-by-frame at 10fps when the window is on a different macOS Space, and full-screen avfoundation as a last resort. It detects which display the window is on (handling multi-monitor and negative coordinates) and computes physical-pixel crop bounds from logical-point geometry using the display's backing scale factor.
- Coordination with the in-game `liveclientdata` API on `127.0.0.1:2999` to detect when the replay is loaded, what game time it is currently at, and whether playback was actually at 1× (the script warns if speed drifts >15%, which would put commentary out of sync).

### Iteration

The work happened over six weeks. Major direction changes that are visible in the repo:

- **Bark TTS → edge-tts as default.** Bark sounded better but needed a GPU droplet, took 60s+ per line, and crashed on long inputs. Edge-tts runs on CPU, free, in ~0.5s/line. Bark is kept as an opt-in engine.
- **Cloudflare Workers AI → OpenRouter.** Workers AI's LLaMA 3 70B was rate-limited and frequently returned non-JSON. OpenRouter on LLaMA 3.3 70B was cleaner and let me use student credits.
- **Segment-by-segment → windowed pipeline.** Segment-by-segment lines drifted out of sync across cuts. The windowed pipeline + cluster + snap-to-event approach is what made the demo watchable.
- **Naive prompts → state-tracking prompts.** Early demos confidently claimed Red had Baron buff seven minutes after it expired. The running-tally state lines and the explicit anti-hallucination section are the result of watching ~30 failure cases.

A `git log --all` only shows five commits because most of the work lives in unstaged changes on `main` while I iterated; the demo MP4, SRT files, audio audit folders, and per-iteration test outputs (`test_5min.mp4`, `test_full2.mp4`, etc.) in the repo root are the artifacts of that iteration loop.

---

## Evaluation & Evidence

### Unit tests

`tests/test_events.py` and `tests/test_segments.py` cover the event-scoring layer that downstream commentary depends on: first-blood detection, solo-kill scoring, multi-kill detection via the Riot API field, elder dragon scoring higher than regular dragon, role tags in event labels, and segment clustering by phase and gap. `make test` runs them with coverage.

```bash
make test
make lint     # ruff check + format
```

### Pronunciation audit

LLM names mean nothing if TTS pronounces "Hwei" as "wee" and "Briar" as "brittler" (real failures from early demos). `scripts/audit_pronunciations.py` pulls the canonical champion list from Data Dragon, compares it against the `_NAME_FIXES` table in `tts/edge_engine.py`, and renders A/B audio samples for each entry under `audio_audit/<name>/<variant>_<voice>.mp3` for human listening.

- `--coverage` reports which of the ~167 canonical champions have a respelling vs. which read natively well.
- Current state: **142 respellings** across the champion roster, audited against both `en-US-GuyNeural` (PBP) and `en-US-ChristopherNeural` (Color).

### End-to-end demo

`demo.mp4` (5 minutes, in repo root) is the headline artifact: a real captured League replay window with ReplayCaster commentary overlaid. `demo.srt` is the subtitle track for accessibility and lets a viewer evaluate timing without audio.

Iterated demo outputs are committed alongside it so the progression is auditable: `test.mp4` (first minimap-only end-to-end run), `test_2min.mp4`, `test_5min.mp4`, `test_full.mp4`, `test_full2.mp4`, `output.mp4` (each represents a working pipeline run at a different stage of the prompt + timing work).

### Failure analysis

Observed failure modes and what was done about each:

| Failure | Fix |
|---|---|
| Audio bleed across event cuts | Cluster compression + word-budget caps + last-5s reserve in the window |
| LLM drifting out of sync with events | Snap-to-event for PBP anchors after generation |
| Hallucinated dragon soul / baron buff state | Running tallies injected as `[state after: ...]` lines |
| Hallucinated map positions ("Red is sieging" when Blue was) | Explicit "no map-position claims without a supporting event in 20s" rule |
| Per-line TTS too slow on Bark / GPU dependency | Switched default to edge-tts (CPU, free) |
| Replay window unrecordable across Spaces | Core Graphics frame-by-frame fallback in `replay/capture.py` |
| Replay scrubbing at 2× drifting commentary timing | `make_demo.py` warns if measured `speed_ratio` is outside [0.85, 1.15] |
| Champion mispronunciations | `_NAME_FIXES` respelling table + `audit_pronunciations.py` A/B harness |

### Known limitations

- **No vision data.** The Riot timeline doesn't expose ward placements or fog-of-war, so color commentary cannot reference vision setups accurately. The prompt instructs the LLM not to invent them, but a stronger version of this project would need the Spectator-v5 vision data.
- **No champion-position interpolation between minute frames in commentary.** Riot's timeline samples participant positions every 60s. The minimap interpolates cubically between frames, but the LLM gets snapshots, which is why "no map-position claims" is the safer rule.
- **Demo is macOS-only for replay capture.** The LCU client is cross-platform but `replay/capture.py` uses Quartz / avfoundation. Linux/Windows would need separate capture backends.
- **English only.** Both voices are en-US. Edge-tts supports other locales but no port work has been done.
- **Commentary quality varies with match drama.** Stomps with no fights are still hard to make interesting because there's nothing to react to. This is a content problem more than a technical one.

---

## Architecture

```
replaycaster/
├── cli.py              # Typer CLI: `cast`, `events`
├── config.py           # Pydantic Settings, reads .env
├── pipeline.py         # Orchestrator + run_windowed_pipeline (cluster/snap/gap-fill)
├── riot/
│   ├── client.py       # Async Match-v5 client, semaphore(5), 429 backoff
│   ├── models.py       # Pydantic models for Match-v5 + Timeline
│   └── constants.py    # Champion / monster / building name lookups
├── analysis/
│   ├── events.py       # Event extraction + 0-100 importance scoring
│   ├── segments.py     # Narrative beat clustering by phase + gap
│   └── context.py      # Per-segment game state (gold, KDA, drakes, barons)
├── narration/
│   ├── llm.py          # OpenRouter (LLaMA 3.3 70B) async client + retries
│   ├── prompts.py      # Dual-caster personas, anti-hallucination rules
│   └── script.py       # Script model + SRT export
├── tts/
│   ├── edge_engine.py  # edge-tts (default, CPU) + _NAME_FIXES respellings
│   ├── engine.py       # Bark (optional, GPU)
│   └── mixer.py        # Anchor-preserving overlap resolver
├── renderer/
│   ├── minimap.py      # Frame-by-frame minimap rendering (PIL)
│   ├── interpolation.py# Cubic spline position smoothing
│   ├── overlay.py      # Scoreboard, gold graph, subtitle overlay
│   └── compositor.py   # FFmpeg assembly (H.264, 30fps, 1280x720)
└── replay/
    ├── lcu.py          # League client lockfile + LCU API client
    └── capture.py      # avfoundation / CoreGraphics screen capture
```

Key design choices:

- **Async throughout.** Riot client, OpenRouter calls, and edge-tts rendering all use asyncio with bounded concurrency.
- **Config via Pydantic Settings** with `.env` for secrets — no hard-coded keys.
- **CLI via Typer** with two commands so the events preview can be run cheaply (no LLM call) before committing to a full pipeline run.
- **Tests via pytest-asyncio + respx** so HTTP-bound code can be unit-tested without hitting Riot.

---

## Cost & Compute

The full pipeline runs on free / student-credit infrastructure:

| Component | Service | Cost for a 30-min game |
|---|---|---|
| Match data | Riot Developer API | Free |
| LLM | OpenRouter (LLaMA 3.3 70B) | ~$0.02 |
| TTS | edge-tts (Microsoft Neural voices) | Free |
| Pipeline + FFmpeg | Local laptop or DigitalOcean droplet | Free / credits |

Total wall-clock for a 5-minute window: ~90s on a MacBook (M-series), dominated by edge-tts rendering and the LLM call.

---

## Process, Integrity & AI Usage Disclosure

**AI assistance.** This project was built with substantial use of Anthropic's Claude (Claude Code in the terminal) as a pair programmer. Concretely:

- Roughly half of the code in `replaycaster/` was drafted by Claude based on my designs and then edited, debugged, and refactored by me — the prompts in `narration/prompts.py` in particular went through many cycles of "Claude drafts, I run, I observe a failure, I describe it, Claude revises."
- Architectural decisions (windowed vs. segment-based pipeline, cluster compression, snap-to-event, anchor-preserving mixer, LCU + screen-capture replay overlay) were mine.
- The pronunciation table, the choice of LLaMA 3.3 70B on OpenRouter, the choice of edge-tts as default, the migration off Bark/Cloudflare, and the failure-mode taxonomy in this README came out of running real demos and watching them fail.
- The LLM that actually generates commentary at runtime is Meta's LLaMA 3.3 70B Instruct via OpenRouter — *not* Claude.
- This README itself was drafted with Claude's help and edited by me.

**Third-party code & assets.**

- [Riot Games Developer API](https://developer.riotgames.com/) — match data and timeline. Used under the Riot Developer API terms.
- [Data Dragon](https://developer.riotgames.com/docs/lol#data-dragon) — champion icons, minimap art, canonical champion list. © Riot Games.
- [LCU / Live Client Data API](https://developer.riotgames.com/docs/lol#league-client-api) — undocumented but publicly known endpoints for replay download/launch and in-game state.
- [edge-tts](https://github.com/rany2/edge-tts) — Microsoft Edge TTS reverse-engineered client (MIT).
- [Bark](https://github.com/suno-ai/bark) — optional GPU TTS engine (MIT).
- [OpenRouter](https://openrouter.ai/) — LLM gateway.

No code was forked or copied from an existing "League commentary" project; nothing of that kind existed when I started, and I have not found one since.

**Repo.** Public at the URL above. The commit history is sparse (5 commits) because most iteration happened on unstaged changes on `main`; the in-tree per-iteration outputs (`test_*.mp4`, `test_*.srt`, `output.mp4`, the `audio_audit/` directory) are the development artifacts that show the progression.

**Acknowledgments.** Thanks to the CS 153 staff for the project structure and feedback. League broadcasting style references: CaptainFlowers, Quickshot (PBP), Caedrel, Kobe (Color).

---

## License

MIT.

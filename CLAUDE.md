# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

ReplayCaster generates AI dual-caster commentary for League of Legends replays. It fetches match data from the Riot API, scores and segments events, generates play-by-play + color commentary via LLM, renders TTS audio, animates a minimap, and composites everything into an MP4.

## Commands

```bash
make install          # pip install -e ".[dev]"
make install-tts      # pip install -e ".[dev,tts]" (GPU Bark TTS)
make fetch-assets     # Download champion icons from Data Dragon
make test             # pytest tests/ -v --cov=replaycaster --cov-report=term-missing
make lint             # ruff check + ruff format --check
make run MATCH_ID=NA1_xxx REGION=americas    # Full pipeline
make run-notts MATCH_ID=NA1_xxx              # Pipeline without audio
```

Run a single test: `pytest tests/test_events.py -v -k "test_name"`

## Architecture

Pipeline stages (orchestrated by `pipeline.py`):

1. **riot/** — Async Riot Match-v5 API client. `RiotClient` uses httpx with semaphore(5) concurrency and 429 backoff. Pydantic models in `models.py`, champion/monster name lookups in `constants.py`.

2. **analysis/** — `events.py` extracts timeline events and scores them 0-100 (pentakill=100, baron=85, dragon=60, solo kill=50, tower=45, plate=10). Multi-kill detection uses a 10s grouping window. `segments.py` clusters scored events into narrative beats by game phase (early <14min, mid <25min, late) with 30s gap threshold. `context.py` builds per-segment game state summaries (gold, kills, objectives).

3. **narration/** — `llm.py` calls OpenRouter API. Default model in `config.py` is `anthropic/claude-sonnet-4`; the project also supports `meta-llama/llama-3.3-70b-instruct` (cheaper, what the demo video was recorded with) via the `OPENROUTER_MODEL` env override. Two caster personas defined in `prompts.py`: energetic PBP and analytical Color. Returns JSON with caster type, text, delay_s. Segments processed concurrently via `asyncio.gather()`.

4. **tts/** — Default: `edge_engine.py` (edge-tts, CPU, free, Microsoft voices: `en-US-GuyNeural` for PBP, `en-US-ChristopherNeural` for Color). Optional: `engine.py` (Bark, GPU). `mixer.py` handles audio alignment.

5. **renderer/** — `minimap.py` renders champion positions frame-by-frame using PIL. `interpolation.py` smooths positions with cubic spline. `overlay.py` adds scoreboard, gold graph, subtitles. `compositor.py` assembles via FFmpeg (H.264, 30fps, 1280x720).

## Key Design Details

- Async throughout: Riot client, LLM calls, and EdgeTTS all use asyncio
- Config via Pydantic Settings in `config.py`, reads from `.env` (RIOT_API_KEY, OPENROUTER_API_KEY)
- CLI built with Typer: two commands `cast` (full pipeline) and `events` (preview scored events)
- Tests use pytest-asyncio (auto mode) and respx for HTTP mocking
- Ruff for linting: Python 3.11+, line length 100

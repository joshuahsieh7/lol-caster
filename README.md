# ReplayCaster

AI-generated dual-caster commentary for League of Legends replays.

ReplayCaster takes any completed League of Legends match and produces a narrated video with play-by-play and color commentary over an animated 2D minimap — giving every game a broadcast-quality cast.

## How It Works

```
Match ID → Riot API → Event Scoring → Narrative Segmentation → LLM Commentary → TTS Audio → Minimap Animation → Final Video
```

1. **Data ingestion** — Fetches match data and timeline from the Riot Match-v5 API
2. **Event analysis** — Scores events by importance (pentakills, baron steals, solo kills, etc.) and groups them into narrative beats
3. **Commentary generation** — An LLM generates a dual-caster script: an energetic play-by-play caster for action moments and an analytical color caster for strategic insight
4. **Text-to-speech** — Bark TTS renders the script with two distinct voices and emotion control
5. **Minimap rendering** — Animates champion positions, kills, and objectives on a top-down map with scoreboard and gold graph overlays
6. **Video compositing** — FFmpeg combines the animation and audio into a final MP4

## Setup

### Prerequisites

- Python 3.11+
- FFmpeg (`brew install ffmpeg` on macOS)
- A [Riot Developer API key](https://developer.riotgames.com/)
- Cloudflare Workers AI credentials (for LLM inference)

### Installation

```bash
git clone https://github.com/yourusername/replaycaster.git
cd replaycaster

# Install dependencies
make install

# Download champion icons and minimap from Data Dragon
make fetch-assets

# Configure API keys
cp .env.example .env
# Edit .env with your RIOT_API_KEY, CF_ACCOUNT_ID, CF_API_TOKEN
```

### TTS (optional — requires GPU)

```bash
# Only needed if you want audio commentary
make install-tts
```

## Usage

### Generate a full cast

```bash
replaycaster cast NA1_4953479763 --region americas --output my_game.mp4
```

### Preview events without generating video

```bash
replaycaster events NA1_4953479763 --region americas
```

This prints a scored event timeline and narrative segments — useful for verifying data before a full pipeline run.

### Skip TTS (subtitles only)

```bash
replaycaster cast NA1_4953479763 --skip-tts --output my_game.mp4
```

Produces a silent video with an `.srt` subtitle file containing the commentary script.

### Options

| Flag | Description |
|------|-------------|
| `--region`, `-r` | Riot API routing region (`americas`, `europe`, `asia`, `sea`) |
| `--output`, `-o` | Output file path (default: `output.mp4`) |
| `--skip-tts` | Skip audio generation, export subtitles instead |
| `--verbose`, `-v` | Show detailed progress and event previews |

## Architecture

```
replaycaster/
├── cli.py              # Typer CLI entrypoint
├── config.py           # Environment config (Pydantic Settings)
├── pipeline.py         # Orchestrates all stages
├── riot/
│   ├── client.py       # Async Riot API client with rate limiting
│   ├── models.py       # Pydantic models for Match-v5 + Timeline
│   └── constants.py    # Champion/monster/building name maps
├── analysis/
│   ├── events.py       # Event extraction + importance scoring
│   ├── segments.py     # Narrative beat grouping
│   └── context.py      # Per-segment game state (gold, KDA, objectives)
├── narration/
│   ├── llm.py          # Cloudflare Workers AI client
│   ├── prompts.py      # Dual-caster persona prompts
│   └── script.py       # Script model with SRT export
├── tts/
│   ├── engine.py       # Bark TTS wrapper (two voices)
│   └── mixer.py        # Audio alignment and mixing
└── renderer/
    ├── minimap.py       # Frame-by-frame minimap rendering
    ├── overlay.py       # Scoreboard, gold graph, subtitles
    ├── interpolation.py # Cubic spline position smoothing
    └── compositor.py    # FFmpeg video assembly
```

## Event Scoring

Events are scored 0–100 to determine what gets narrated:

| Event | Score |
|-------|-------|
| Pentakill | 100 |
| Quadrakill | 90 |
| Baron / Elder Dragon | 85 |
| Triple Kill | 80 |
| First Blood | 75 |
| Dragon / Herald | 60 |
| Solo Kill | 50 |
| Tower / Inhibitor | 45 |
| Assisted Kill | 30 |
| Turret Plate | 10 |

## Compute & Cost

This project runs entirely on free/credited infrastructure:

| Component | Service | Cost |
|-----------|---------|------|
| LLM inference | Cloudflare Workers AI (LLaMA 3 70B) | Free (credits) |
| TTS rendering | Bark on DigitalOcean GPU droplet | Free (credits) |
| Pipeline + FFmpeg | DigitalOcean droplet or local | Free (credits) |
| Match data | Riot API | Free |

## Development

```bash
# Run tests
make test

# Lint
make lint

# Capture a real match as a test fixture
python scripts/capture_fixture.py NA1_4953479763
```

## Acknowledgments

- [Riot Games Developer API](https://developer.riotgames.com/) for match data
- [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/) for LLM inference
- [Bark](https://github.com/suno-ai/bark) for text-to-speech
- [Data Dragon](https://developer.riotgames.com/docs/lol#data-dragon) for champion assets

## License

MIT

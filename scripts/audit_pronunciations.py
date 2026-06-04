"""Render edge-tts pronunciation samples for a list of champion names.

Two modes:

1. Single mode (default): renders the current `_NAME_FIXES` substitution
   for each name at both voices, in a short broadcast sentence.

       python scripts/audit_pronunciations.py
       python scripts/audit_pronunciations.py --names Hwei,Diana

2. Variants mode: renders MULTIPLE candidate respellings per name so you
   can A/B them. Edit the VARIANTS dict below to add candidates.

       python scripts/audit_pronunciations.py --variants
       python scripts/audit_pronunciations.py --variants --names Hwei,Diana

Output goes to `audio_audit/<name>/<variant>_<voice>.mp3`. Open the folder
and listen with QuickLook or any media player.
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

import edge_tts
import httpx

from replaycaster.tts.edge_engine import EdgeTTSEngine, _fix_names, _NAME_FIXES

DEFAULT_NAMES = [
    "Garen", "Briar", "Hwei", "Varus", "Seraphine",
    "Nasus", "Diana", "Xerath", "Jinx", "Leona",
]


def _fetch_all_champion_ids() -> list[str]:
    """Pull the canonical list of champion internal IDs from Data Dragon."""
    versions = httpx.get(
        "https://ddragon.leagueoflegends.com/api/versions.json", timeout=30
    ).json()
    latest = versions[0]
    data = httpx.get(
        f"https://ddragon.leagueoflegends.com/cdn/{latest}/data/en_US/champion.json",
        timeout=30,
    ).json()["data"]
    return sorted(info["id"] for info in data.values())


def _coverage_report() -> None:
    """Print which canonical champions have/don't have a respelling."""
    all_ids = _fetch_all_champion_ids()
    fixed = {k.lower(): v for k, v in _NAME_FIXES.items()}
    covered, native = [], []
    for cid in all_ids:
        if cid.lower() in fixed:
            covered.append(cid)
        else:
            native.append(cid)
    print(f"Coverage: {len(covered)}/{len(all_ids)} champions have respellings.")
    print(f"  {len(native)} fall through to native edge-tts:")
    for cid in native:
        print(f"    {cid}")

# Candidate respellings to A/B for tricky names. The first entry is the
# current one in _NAME_FIXES (or the raw name if not in the dict).
VARIANTS: dict[str, list[str]] = {
    "Hwei":      ["Hway", "Way", "Weigh", "Hwey"],
    "Xerath":    ["Zair-ath", "Zairath", "Zerath", "Zeerath"],
    "Briar":     ["Bry-er", "Brier", "Bryer"],
    "Seraphine": ["Sair-uh-feen", "Sara-feen", "Seraphine", "Sair-a-feen"],
    "Garen":     ["Gair-en", "Garen", "Gairen", "Gar-en"],
    "Nasus":     ["Nay-sus", "Nasus", "Naysus"],
    "Varus":     ["Vair-us", "Varus", "Vairus"],
    "Leona":     ["Lee-oh-na", "Leona", "Leeohna"],
    "Diana":     ["Dye-anna", "Die-anna", "Dyana", "Diana"],
    "Jinx":      ["Jinx"],
}


def _sentence(name: str) -> str:
    return f"{name} cleans up the back line! That's a huge play from {name}."


async def render(text: str, voice: str, rate: str, out_path: Path) -> None:
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch="+0Hz")
    await comm.save(str(out_path))


async def run_single(names: list[str], out_dir: Path) -> None:
    """Render the current _NAME_FIXES substitution per name."""
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Rendering {len(names)} names → {out_dir}/")
    for name in names:
        text = _fix_names(_sentence(name))
        for label, voice, rate in [
            ("pbp", EdgeTTSEngine.PBP_VOICE, "+12%"),
            ("color", EdgeTTSEngine.COLOR_VOICE, "-8%"),
        ]:
            out = out_dir / f"{name.lower()}_{label}.mp3"
            await render(text, voice, rate, out)
        print(f"  {name:<12} text → {text}")
    print(f"\nDone. Listen with:  open {out_dir}/")


async def run_variants(names: list[str], out_dir: Path) -> None:
    """Render every candidate respelling per name so you can A/B them."""
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Rendering variants for {len(names)} names → {out_dir}/")
    for name in names:
        if name not in VARIANTS:
            print(f"  {name}: no variants defined, skipping")
            continue
        name_dir = out_dir / name.lower()
        name_dir.mkdir(exist_ok=True)
        for variant in VARIANTS[name]:
            text = _sentence(name).replace(name, variant)
            # Just one voice per variant — pbp at +5% rate, neutral pitch
            safe = variant.replace(" ", "_").replace("'", "")
            out = name_dir / f"{safe}.mp3"
            await render(text, EdgeTTSEngine.PBP_VOICE, "+5%", out)
            print(f"  {name:<12} variant '{variant}' → {out}")
            await asyncio.sleep(0.4)  # avoid edge-tts rate limit
    print(f"\nDone. Listen with:  open {out_dir}/")


async def main(names: list[str], out_dir: Path, variants_mode: bool) -> None:
    if variants_mode:
        await run_variants(names, out_dir)
    else:
        await run_single(names, out_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--names",
        type=lambda s: [x.strip() for x in s.split(",") if x.strip()],
        default=DEFAULT_NAMES,
    )
    ap.add_argument("--out-dir", type=Path, default=Path("audio_audit"))
    ap.add_argument(
        "--variants", action="store_true",
        help="Render multiple candidate respellings per name (A/B mode).",
    )
    ap.add_argument(
        "--all", action="store_true",
        help="Use every champion from Data Dragon (overrides --names).",
    )
    ap.add_argument(
        "--coverage", action="store_true",
        help="Print which canonical champions have respellings and which fall "
             "through to native TTS. Doesn't render audio.",
    )
    args = ap.parse_args()
    if args.coverage:
        _coverage_report()
    else:
        names = _fetch_all_champion_ids() if args.all else args.names
        asyncio.run(main(names, args.out_dir, args.variants))

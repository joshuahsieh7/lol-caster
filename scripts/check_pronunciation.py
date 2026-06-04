"""Interactive pronunciation audit + auto-fix for champion names.

For each champion: render the current respelling via edge-tts, play it via
macOS `afplay`, ask if it sounds right. If not, prompt for a new respelling,
render, play, repeat. At the end, write all changes back to
`replaycaster/tts/edge_engine.py:_NAME_FIXES`.

Usage:
  python scripts/check_pronunciation.py Hwei
  python scripts/check_pronunciation.py Hwei Xerath Seraphine
  python scripts/check_pronunciation.py --all              # every champion in Data Dragon
  python scripts/check_pronunciation.py --uncovered        # champions without a respelling
  python scripts/check_pronunciation.py Hwei --no-edit     # just listen, don't apply changes
  python scripts/check_pronunciation.py --voice color      # use the Color voice instead of PBP
"""
from __future__ import annotations

import argparse
import asyncio
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import edge_tts
import httpx

from replaycaster.tts.edge_engine import EdgeTTSEngine, _NAME_FIXES

_EDGE_ENGINE_PATH = (
    Path(__file__).parent.parent / "replaycaster" / "tts" / "edge_engine.py"
)

# Render the name inside a short broadcast sentence — names sound different
# in context than in isolation.
_SAMPLE_SENTENCE = (
    "{name} cleans up the back line! That's a huge play from {name}."
)


@dataclass
class Verdict:
    """User's verdict on one champion's pronunciation."""
    name: str
    final_respelling: str | None  # None means "unchanged"
    approved: bool                # did the user finally say "y"?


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


async def _render(text: str, voice: str, rate: str, out_path: Path) -> None:
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch="+0Hz")
    await comm.save(str(out_path))


def _play(mp3_path: Path) -> None:
    """Play audio via macOS afplay (blocks until done)."""
    if not shutil.which("afplay"):
        print("[warn] `afplay` not found — install macOS audio tools or open manually:")
        print(f"  open {mp3_path}")
        return
    subprocess.run(["afplay", str(mp3_path)], check=False)


def _prompt(msg: str, valid: set[str]) -> str:
    """Read a single keystroke (or word) until user picks from `valid`."""
    while True:
        choice = input(msg).strip().lower()
        if choice in valid:
            return choice
        print(f"  (one of: {', '.join(sorted(valid))})")


async def audit_one(
    name: str,
    voice: str,
    rate: str,
    tmpdir: Path,
) -> Verdict:
    """Walk the user through verifying one champion's pronunciation."""
    current = _NAME_FIXES.get(name, name)
    in_dict = "(no respelling — using native pronunciation)" if name not in _NAME_FIXES else ""
    print(f"\n=== {name} === currently: {current!r}  {in_dict}")

    text = _SAMPLE_SENTENCE.format(name=current)
    out = tmpdir / f"{name}_attempt0.mp3"
    await _render(text, voice, rate, out)
    _play(out)

    attempt = 0
    while True:
        choice = _prompt(
            "  Sound right? [y]es / [n]o / [r]eplay / [s]kip / [q]uit: ",
            {"y", "n", "r", "s", "q"},
        )
        if choice == "q":
            raise KeyboardInterrupt
        if choice == "s":
            return Verdict(name, None, False)
        if choice == "r":
            _play(out)
            continue
        if choice == "y":
            # If the user fixed it during this session, save the latest respelling
            saved = current if attempt > 0 else None
            return Verdict(name, saved, True)
        # choice == "n"
        new_spelling = input("  Try this respelling: ").strip()
        if not new_spelling:
            print("  (empty — keeping current)")
            continue
        attempt += 1
        current = new_spelling
        text = _SAMPLE_SENTENCE.format(name=current)
        out = tmpdir / f"{name}_attempt{attempt}.mp3"
        await _render(text, voice, rate, out)
        _play(out)


def apply_to_edge_engine(verdicts: list[Verdict]) -> None:
    """Write approved changes back to _NAME_FIXES in edge_engine.py.

    Strategy: read the source as text, find the _NAME_FIXES dict block, and
    surgically replace existing entries or append new ones. Keeps comments and
    layout intact for everything else.
    """
    changes = [v for v in verdicts if v.final_respelling is not None]
    if not changes:
        print("\nNo changes to apply.")
        return

    src = _EDGE_ENGINE_PATH.read_text()
    for v in changes:
        # Match: "Name": "anything",  (with optional trailing comment)
        pattern = re.compile(
            rf'^(\s*)"{re.escape(v.name)}"\s*:\s*"[^"]*",(.*?)$',
            flags=re.MULTILINE,
        )
        replacement = rf'\1"{v.name}": "{v.final_respelling}",\2'
        new_src, n = pattern.subn(replacement, src)
        if n > 0:
            src = new_src
            print(f"  updated {v.name}: → {v.final_respelling!r}")
        else:
            # Not present — insert before closing brace of _NAME_FIXES
            # Find the line matching `}` that closes the dict
            closing = re.search(
                r"^}\s*$",
                src[src.index("_NAME_FIXES"):],
                flags=re.MULTILINE,
            )
            if closing is None:
                print(f"  [warn] couldn't find _NAME_FIXES closing brace, skipping {v.name}")
                continue
            insert_at = src.index("_NAME_FIXES") + closing.start()
            entry = f'    "{v.name}": "{v.final_respelling}",\n'
            src = src[:insert_at] + entry + src[insert_at:]
            print(f"  added {v.name}: {v.final_respelling!r}")

    _EDGE_ENGINE_PATH.write_text(src)
    print(f"\nWrote {len(changes)} update(s) to {_EDGE_ENGINE_PATH.name}")


def select_names(args: argparse.Namespace) -> list[str]:
    if args.uncovered:
        all_ids = _fetch_all_champion_ids()
        fixed = {k.lower() for k in _NAME_FIXES}
        return [n for n in all_ids if n.lower() not in fixed]
    if args.all:
        return _fetch_all_champion_ids()
    return list(args.names)


async def main(args: argparse.Namespace) -> None:
    names = select_names(args)
    if not names:
        print("No names to audit.")
        return

    voice_attr = "PBP_VOICE" if args.voice == "pbp" else "COLOR_VOICE"
    voice = getattr(EdgeTTSEngine, voice_attr)
    rate = "+12%" if args.voice == "pbp" else "-8%"

    print(f"Auditing {len(names)} champion(s) with voice={voice} rate={rate}")
    print("Tip: press [r] to replay if you missed a name; [q] to quit and apply changes so far.\n")

    verdicts: list[Verdict] = []
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        try:
            for n in names:
                verdicts.append(await audit_one(n, voice, rate, tmpdir))
        except KeyboardInterrupt:
            print("\n[interrupted by user]")

    print(f"\nDone — {sum(v.approved for v in verdicts)} approved, "
          f"{sum(1 for v in verdicts if v.final_respelling)} changed, "
          f"{sum(1 for v in verdicts if not v.approved and v.final_respelling is None)} skipped")

    if args.no_edit:
        print("(--no-edit: not writing changes)")
        for v in verdicts:
            if v.final_respelling:
                print(f"  would set {v.name} → {v.final_respelling!r}")
        return

    apply_to_edge_engine(verdicts)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("names", nargs="*", help="Champion internal IDs (e.g. Hwei Xerath)")
    ap.add_argument("--all", action="store_true",
                    help="Audit every champion in Data Dragon.")
    ap.add_argument("--uncovered", action="store_true",
                    help="Only audit champions that don't have a respelling.")
    ap.add_argument("--voice", choices=["pbp", "color"], default="pbp",
                    help="Which TTS voice to use (default: pbp).")
    ap.add_argument("--no-edit", action="store_true",
                    help="Just listen — don't write back to edge_engine.py.")
    args = ap.parse_args()

    if not args.names and not args.all and not args.uncovered:
        ap.error("Provide at least one champion name, or --all, or --uncovered.")
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        sys.exit(130)

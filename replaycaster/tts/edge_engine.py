from __future__ import annotations

import asyncio
import re
from pathlib import Path

from pydub import AudioSegment
from rich.console import Console

from replaycaster.narration.script import Script, ScriptLine

_console = Console()

# Concurrency limit for Edge TTS network calls
_SEMAPHORE_LIMIT = 5

# Broadcast pronunciation respellings for every League champion.
# Keys are Riot internal champion IDs (matches `Participant.champion_name` in
# `riot/models.py`); values are TTS-friendly phonetic spellings.
#
# Style notes:
# - Compound names (those Riot writes without spaces, like "AurelionSol") use
#   the spaced display form so the voice doesn't run syllables together.
# - For champions whose name is a non-English proper noun, we hand-tune to the
#   pronunciation pros use on broadcast (CaptainFlowers, Caedrel, etc.).
# - Truly English-sounding names (Annie, Ashe, Jinx, Lux, Pyke, ...) are left
#   out so Neural voices handle them natively.
# - Verified against edge-tts Andrew (`en-US-AndrewNeural`) and Brian
#   (`en-US-BrianNeural`) — the voices we use for PBP/Color.
_NAME_FIXES: dict[str, str] = {
    # ---------------- Compound / spaced names ----------------
    "AurelionSol": "Aurelion Sol",
    "Belveth": "Bel Veth",
    "Chogath": "Cho'Gath",
    "ChoGath": "Cho'Gath",
    "DrMundo": "Doctor Mundo",
    "JarvanIV": "Jarvan the Fourth",
    "Kaisa": "Kai-sah",
    "KaiSa": "Kai-sah",
    "Khazix": "Kah-zix",
    "KhaZix": "Kah-zix",
    "KogMaw": "Kog Maw",
    "KSante": "K-Sante",
    "Leblanc": "Luh-blonk",
    "LeBlanc": "Luh-blonk",
    "LeeSin": "Lee Sin",
    "MasterYi": "Master Yi",
    "MissFortune": "Miss Fortune",
    "MonkeyKing": "Wukong",
    "RekSai": "Rek Sai",
    "Renata": "Reh-nah-ta Glask",
    "TahmKench": "Tahm Kench",
    "TwistedFate": "Twisted Fate",
    "Velkoz": "Vel Koz",
    "VelKoz": "Vel Koz",
    "XinZhao": "Shin Zhao",

    # ---------------- Phonetic respellings (A–E) ----------------
    "Aatrox": "AY-trox",
    "Ahri": "Ah-ree",
    "Akali": "Ah-kah-lee",
    "Akshan": "Ahk-shan",
    "Alistar": "AL-uh-star",
    "Ambessa": "Am-bess-uh",
    "Amumu": "Ah-moo-moo",
    "Anivia": "Uh-niv-ee-uh",
    "Aphelios": "Ah-fee-lee-os",
    "Aurora": "Ah-ROAR-uh",
    "Azir": "Ah-zeer",
    "Braum": "Brom",
    "Briar": "Bry-er",            # like "fryer"
    "Caitlyn": "Kate-lin",
    "Camille": "Cuh-MEEL",
    "Cassiopeia": "Cass-ee-oh-PEE-uh",
    "Corki": "Cor-key",
    "Darius": "Dare-ee-us",
    "Diana": "Dye-anna",          # die-ANN-uh — like Princess Diana
    "Draven": "Dray-ven",
    "Ekko": "Eck-oh",
    "Elise": "Eh-LEES",
    "Evelynn": "Eh-vuh-lin",
    "Ezreal": "EZ-ree-uhl",

    # ---------------- F–N ----------------
    "Fiora": "Fee-OR-uh",
    "Galio": "Gah-lee-oh",
    "Garen": "Gair-en",           # rhymes with "Karen"
    "Gnar": "Nar",                 # silent G
    "Gragas": "Gray-gus",
    "Hecarim": "Heck-uh-rim",
    "Heimerdinger": "High-mer-dinger",
    "Hwei": "Hwhay",              # H + "whay" — blends H into way as one syllable
    "Illaoi": "Ih-LAY-oh-eye",
    "Irelia": "Eye-REE-lee-uh",
    "Ivern": "Eye-vern",
    "Jayce": "Jayce",
    "Jhin": "Jin",                 # silent H
    "Kalista": "Kuh-LISS-tuh",
    "Karthus": "Kar-thus",
    "Kassadin": "Kass-uh-din",
    "Katarina": "Kat-uh-REE-nuh",
    "Kennen": "Ken-en",
    "Leona": "Leeohna",           # single-word form — flows best in Neural voices
    "Lillia": "LILL-ee-uh",
    "Lissandra": "Liss-AN-druh",
    "Lucian": "Loo-shun",
    "Malphite": "MAL-fight",
    "Malzahar": "Mal-zuh-har",
    "Maokai": "May-oh-kai",
    "Milio": "Meel-ee-oh",
    "Mordekaiser": "Mor-duh-KYE-zer",
    "Morgana": "Mor-GAH-nuh",
    "Naafiri": "Nah-FEER-ee",
    "Nami": "Nah-mee",
    "Nasus": "Nahssus",           # doubled-s ending gives the right cadence
    "Nautilus": "Naw-tih-lus",
    "Neeko": "Nee-koh",
    "Nidalee": "Nid-uh-lee",
    "Nilah": "Nee-lah",
    "Nocturne": "Knock-turn",
    "Nunu": "Noo-noo",

    # ---------------- O–S ----------------
    "Olaf": "Oh-laff",
    "Orianna": "Or-ee-AN-uh",
    "Ornn": "Orn",
    "Pantheon": "Pan-thee-on",
    "Pyke": "Pike",
    "Qiyana": "Kee-AHN-uh",
    "Rakan": "Rah-kahn",
    "Renekton": "Reh-NECK-ton",
    "Rengar": "Ren-gar",
    "Riven": "RIV-en",
    "Ryze": "Rise",
    "Samira": "Suh-MEER-uh",
    "Sejuani": "Say-JEW-ah-nee",
    "Senna": "Sen-uh",
    "Seraphine": "Sair-uh-feen",  # SAIR-uh-feen, first-syllable stress
    "Sett": "Set",
    "Shaco": "Shah-koh",
    "Shyvana": "Shih-VAH-nuh",
    "Singed": "Sinjd",            # one syllable
    "Sion": "Sigh-on",
    "Sivir": "See-veer",
    "Skarner": "Skar-ner",
    "Smolder": "Smol-der",
    "Sona": "Soh-nuh",
    "Soraka": "Sore-ROCK-uh",
    "Sylas": "Sigh-las",
    "Syndra": "Sin-druh",

    # ---------------- T–Z ----------------
    "Taliyah": "Tah-LEE-uh",
    "Talon": "Tal-on",
    "Taric": "Tare-ik",
    "Teemo": "Tee-moh",
    "Tristana": "Triss-TAH-nuh",
    "Tryndamere": "TRIN-duh-meer",
    "Udyr": "OO-deer",
    "Urgot": "UR-got",
    "Varus": "Vair-us",           # VAIR-us
    "Vayne": "Vane",
    "Veigar": "Vay-gar",
    "Viego": "Vee-AY-go",
    "Vladimir": "Vlad-uh-meer",
    "Volibear": "Volly-bear",
    "Warwick": "WORE-wick",
    "Xayah": "ZAH-yah",
    "Xerath": "Zeh-wrath",        # rhymes with "wrath" — not "math"
    "Yasuo": "Yah-soo-oh",
    "Yone": "Yoh-nay",
    "Yorick": "YOR-ick",
    "Yunara": "Yoo-NAR-uh",
    "Yuumi": "You-mee",
    "Zaahen": "Zah-hen",
    "Zeri": "Zair-ee",
    "Zilean": "Zye-lee-un",
    "Zoe": "Zoh-ee",
    "Zyra": "Zye-ruh",

    # ---------------- Ability / lore terms commonly mispronounced ----------------
    "Demacian": "Duhmahshyan",    # duh-MAH-shyan (3 syllables, flowing)
    "Demacia": "Duhmahsha",       # duh-MAH-sha
}


def _fix_names(text: str) -> str:
    """Fix compound champion names so TTS reads them naturally."""
    for name, fixed in _NAME_FIXES.items():
        text = re.sub(rf"\b{re.escape(name)}\b", fixed, text)
    return text


class EdgeTTSEngine:
    """Edge TTS engine using Microsoft's free TTS service with prosody controls."""

    # Conversational voices sound more natural than News/Novel voices
    PBP_VOICE = "en-US-AndrewNeural"  # Expressive conversational voice for PBP
    COLOR_VOICE = "en-US-BrianNeural"  # Calm conversational voice for color

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            raise RuntimeError("edge-tts not installed. Run: pip install edge-tts")

    def _get_prosody(self, line: ScriptLine) -> dict[str, str]:
        """Get rate/pitch parameters based on caster type and intensity."""
        if line.caster == "pbp":
            if line.intensity >= 80:
                return {"rate": "+20%", "pitch": "+10Hz"}
            elif line.intensity >= 60:
                return {"rate": "+12%", "pitch": "+5Hz"}
            else:
                return {"rate": "+5%", "pitch": "+0Hz"}
        else:
            # Color caster: measured, analytical tone
            return {"rate": "-8%", "pitch": "-5Hz"}

    async def _render_line_async(self, line: ScriptLine, index: int) -> Path | None:
        """Render a single script line to an MP3 file with prosody controls."""
        import edge_tts

        voice = self.PBP_VOICE if line.caster == "pbp" else self.COLOR_VOICE
        out_path = self.output_dir / f"line_{index:04d}.mp3"
        prosody = self._get_prosody(line)

        # Fix compound champion names for natural speech
        text = _fix_names(line.text)

        try:
            communicate = edge_tts.Communicate(
                text,
                voice,
                rate=prosody["rate"],
                pitch=prosody["pitch"],
            )
            await communicate.save(str(out_path))

            # Measure actual audio duration and update the script line
            clip = AudioSegment.from_file(str(out_path), format="mp3")
            line.estimated_duration_s = len(clip) / 1000.0

            return out_path
        except Exception as e:
            _console.print(
                f"[yellow]Warning:[/yellow] TTS failed for line {index} "
                f'("{line.text[:40]}...") — {e}'
            )
            # Fallback: try without prosody
            try:
                communicate = edge_tts.Communicate(text, voice)
                await communicate.save(str(out_path))
                clip = AudioSegment.from_file(str(out_path), format="mp3")
                line.estimated_duration_s = len(clip) / 1000.0
                return out_path
            except Exception:
                return None

    async def render_script(self, script: Script) -> list[Path]:
        """Render all script lines to audio files concurrently."""
        semaphore = asyncio.Semaphore(_SEMAPHORE_LIMIT)

        async def render_with_limit(line: ScriptLine, idx: int) -> Path | None:
            async with semaphore:
                return await self._render_line_async(line, idx)

        tasks = [render_with_limit(line, i) for i, line in enumerate(script.lines)]
        results = await asyncio.gather(*tasks)

        paths = []
        for result in results:
            if result is not None:
                paths.append(result)
            else:
                paths.append(Path("/dev/null"))
        return paths

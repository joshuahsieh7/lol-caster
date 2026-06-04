from __future__ import annotations

import asyncio
import json
import re

import httpx
from rich.console import Console

from replaycaster.config import settings
from replaycaster.narration.prompts import (
    PBP_SYSTEM,
    COLOR_SYSTEM,
    build_segment_prompt,
    build_window_prompt,
    build_gap_fill_prompt,
    build_intro_prompt,
    build_outro_prompt,
)
from replaycaster.narration.script import Script, ScriptLine
from replaycaster.analysis.context import SegmentContext
from replaycaster.analysis.segments import NarrativeSegment
from replaycaster.riot.models import MatchDto


_console = Console()

MAX_RETRIES = 3
RETRY_DELAYS = [2, 4, 8]


class CommentaryGenerator:
    def __init__(self):
        self.url = f"{settings.openrouter_base_url}/chat/completions"
        self.headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
        }

    async def generate_segment_commentary(
        self,
        segment: NarrativeSegment,
        context: SegmentContext,
        prev_summary: str = "",
    ) -> list[ScriptLine]:
        """Generate commentary lines for a single narrative segment."""
        event_labels = [e.label for e in segment.events]
        user_prompt = build_segment_prompt(
            phase=segment.phase,
            context_summary=context.summary,
            event_labels=event_labels,
            prev_summary=prev_summary,
        )

        system_prompt = (
            f"You are a League of Legends casting duo.\n\n"
            f"PLAY-BY-PLAY CASTER:\n{PBP_SYSTEM}\n\n"
            f"COLOR CASTER:\n{COLOR_SYSTEM}"
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        raw = await self._call_llm_with_retry(messages, segment.start_ms)
        if raw is None:
            return []
        return self._parse_response(raw, segment.start_ms, intensity=segment.peak_score)

    async def generate_window_commentary(
        self,
        events_with_times: list[tuple[float, str]],
        context_summary: str,
        phase: str,
        window_duration_s: float,
        window_offset_ms: int = 0,
        intensity: int = 60,
    ) -> list[ScriptLine]:
        """Generate continuous commentary for a single time window.

        events_with_times: (seconds-from-window-start, label) pairs.
        window_offset_ms: added to each line's delay so output ScriptLines
        carry absolute game-time stamps (set to 0 if you want video-time).
        """
        # Time budget: each line averages ~4s of audio (PBP ~2.8s, Color ~5s).
        # Even with the resolver's reorder/trim strategies, going much over
        # `W / 6.5` lines for a window of W seconds forces drops. Better to
        # leave room for breathing than overpack.
        min_lines = max(20, int(window_duration_s / 6.5))
        user_prompt = build_window_prompt(
            phase=phase,
            context_summary=context_summary,
            events_with_times=events_with_times,
            duration_s=window_duration_s,
            min_lines=min_lines,
        )
        system_prompt = (
            f"You are a League of Legends casting duo.\n\n"
            f"PLAY-BY-PLAY CASTER:\n{PBP_SYSTEM}\n\n"
            f"COLOR CASTER:\n{COLOR_SYSTEM}"
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        raw = await self._call_llm_with_retry(messages, window_offset_ms)
        if raw is None:
            return []
        return self._parse_response(raw, window_offset_ms, intensity=intensity)

    async def fill_gaps(
        self,
        gaps: list[tuple[float, float]],
        context_summary: str,
        phase: str,
        existing_summary: str,
        intensity: int = 50,
    ) -> list[ScriptLine]:
        """Generate color lines to fill silent gaps in an existing windowed script."""
        if not gaps:
            return []
        user_prompt = build_gap_fill_prompt(
            phase=phase,
            context_summary=context_summary,
            existing_summary=existing_summary,
            gaps=gaps,
        )
        system_prompt = (
            f"You are a League of Legends color commentator filling broadcast pauses.\n\n"
            f"{COLOR_SYSTEM}"
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        raw = await self._call_llm_with_retry(messages, 0)
        if raw is None:
            return []
        return self._parse_response(raw, segment_start_ms=0, intensity=intensity)

    async def generate_intro(self, match: MatchDto) -> list[ScriptLine]:
        """Generate pre-game intro commentary."""
        blue_players = [
            f"{p.champion_name} ({p.team_position or 'FILL'})"
            for p in match.get_team_participants(100)
        ]
        red_players = [
            f"{p.champion_name} ({p.team_position or 'FILL'})"
            for p in match.get_team_participants(200)
        ]

        system_prompt = (
            f"You are a League of Legends casting duo.\n\n"
            f"PLAY-BY-PLAY CASTER:\n{PBP_SYSTEM}\n\n"
            f"COLOR CASTER:\n{COLOR_SYSTEM}"
        )
        user_prompt = build_intro_prompt(blue_players, red_players)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        raw = await self._call_llm_with_retry(messages, 0)
        if raw is None:
            return []
        return self._parse_response(raw, 0)

    async def generate_outro(self, match: MatchDto, game_story: str) -> list[ScriptLine]:
        """Generate post-game wrap-up commentary."""
        winning_team = "Blue"
        for team in match.info.teams:
            if team.win:
                winning_team = "Blue" if team.team_id == 100 else "Red"
                break
        duration_s = match.info.game_duration
        duration = f"{duration_s // 60}m {duration_s % 60}s"

        # Build final stats
        stats_lines = []
        for p in sorted(match.info.participants, key=lambda x: x.team_id):
            team = "Blue" if p.team_id == 100 else "Red"
            stats_lines.append(
                f"{p.champion_name} ({team}, {p.team_position or 'FILL'}): "
                f"{p.kills}/{p.deaths}/{p.assists}, {p.gold_earned:,}g"
            )

        system_prompt = (
            f"You are a League of Legends casting duo.\n\n"
            f"PLAY-BY-PLAY CASTER:\n{PBP_SYSTEM}\n\n"
            f"COLOR CASTER:\n{COLOR_SYSTEM}"
        )
        user_prompt = build_outro_prompt(
            winner=winning_team,
            duration=duration,
            final_stats="\n".join(stats_lines),
            game_story=game_story,
        )

        game_end_ms = match.info.game_duration * 1000

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        raw = await self._call_llm_with_retry(messages, game_end_ms)
        if raw is None:
            return []
        return self._parse_response(raw, game_end_ms)

    async def _call_llm_with_retry(self, messages: list[dict], segment_ms: int) -> str | None:
        """Call LLM with retry logic on failure."""
        last_raw: str | None = None
        for attempt in range(MAX_RETRIES):
            try:
                raw = await self._call_llm(messages)
                last_raw = raw
                # Validate that we can parse it before returning
                self._validate_json(raw)
                return raw
            except _ParseError:
                if attempt < MAX_RETRIES - 1:
                    delay = RETRY_DELAYS[attempt]
                    preview = (last_raw or "")[:300].replace("\n", " ")
                    _console.print(
                        f"[yellow]Retry {attempt + 1}/{MAX_RETRIES}:[/yellow] "
                        f"JSON parse failed for segment at {segment_ms}ms, "
                        f"retrying in {delay}s... (raw head: {preview!r})"
                    )
                    await asyncio.sleep(delay)
                else:
                    preview = (last_raw or "")[:500].replace("\n", " ")
                    _console.print(
                        f"[red]Error:[/red] All {MAX_RETRIES} attempts failed "
                        f"for segment at {segment_ms}ms — skipping. "
                        f"Last raw response head: {preview!r}"
                    )
                    return None
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429 and attempt < MAX_RETRIES - 1:
                    delay = RETRY_DELAYS[attempt]
                    _console.print(f"[yellow]Rate limited:[/yellow] retrying in {delay}s...")
                    await asyncio.sleep(delay)
                else:
                    _console.print(
                        f"[red]HTTP error:[/red] {e.response.status_code} "
                        f"for segment at {segment_ms}ms — skipping"
                    )
                    return None
            except Exception as e:
                _console.print(f"[red]Error:[/red] {e} for segment at {segment_ms}ms — skipping")
                return None
        return None

    def _validate_json(self, raw: str) -> None:
        """Check that the response contains a valid JSON array."""
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return
        except json.JSONDecodeError:
            pass
        # Try extracting JSON array
        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
                if isinstance(data, list):
                    return
            except json.JSONDecodeError:
                pass
        raise _ParseError("No valid JSON array found")

    async def _call_llm(self, messages: list[dict]) -> str:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                self.url,
                headers=self.headers,
                json={
                    "model": settings.openrouter_model,
                    "messages": messages,
                    "max_tokens": 8192,
                    "temperature": settings.openrouter_temperature,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    def _parse_response(
        self, raw: str, segment_start_ms: int, intensity: int = 50
    ) -> list[ScriptLine]:
        """Parse LLM JSON response into ScriptLines."""
        # Try direct JSON parse
        try:
            lines_data = json.loads(raw)
        except json.JSONDecodeError:
            # Try extracting JSON array from response text
            match = re.search(r"\[.*\]", raw, re.DOTALL)
            if not match:
                return []
            try:
                lines_data = json.loads(match.group())
            except json.JSONDecodeError:
                return []

        result = []
        for item in lines_data:
            if not isinstance(item, dict):
                continue
            caster = item.get("caster", "pbp")
            text = item.get("text", "")
            delay = item.get("delay_s", 0)
            if caster not in ("pbp", "color"):
                caster = "pbp"
            if text:
                game_time_ms = segment_start_ms + int(delay * 1000)
                result.append(
                    ScriptLine(
                        caster=caster,
                        text=text,
                        game_time_ms=game_time_ms,
                        intensity=intensity,
                    )
                )
        return result

    def _summarize_lines(self, lines: list[ScriptLine]) -> str:
        """Create a brief narrative summary from generated commentary lines."""
        if not lines:
            return "No significant events occurred."
        texts = [line.text for line in lines[:4]]
        return " ".join(texts)

    async def generate_full_script(
        self,
        segments: list[NarrativeSegment],
        contexts: list[SegmentContext],
        match: MatchDto | None = None,
    ) -> Script:
        """Generate commentary for all segments sequentially with narrative threading."""
        script = Script()

        # Generate intro if match data available
        if match:
            intro_lines = await self.generate_intro(match)
            script.lines.extend(intro_lines)

        # Process segments sequentially for narrative continuity
        prev_summary = ""
        for seg, ctx in zip(segments, contexts):
            lines = await self.generate_segment_commentary(seg, ctx, prev_summary)
            script.lines.extend(lines)
            prev_summary = self._summarize_lines(lines)

        # Generate outro
        if match and script.lines:
            game_story = prev_summary
            outro_lines = await self.generate_outro(match, game_story)
            script.lines.extend(outro_lines)

        script.lines.sort(key=lambda line: line.game_time_ms)
        return script


class _ParseError(Exception):
    pass

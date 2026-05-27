from __future__ import annotations

import asyncio
import json
import re

import httpx
from rich.console import Console

from replaycaster.config import settings
from replaycaster.narration.prompts import PBP_SYSTEM, COLOR_SYSTEM, build_segment_prompt
from replaycaster.narration.script import Script, ScriptLine
from replaycaster.analysis.context import SegmentContext
from replaycaster.analysis.segments import NarrativeSegment


_console = Console()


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
    ) -> list[ScriptLine]:
        """Generate commentary lines for a single narrative segment."""
        event_labels = [e.label for e in segment.events]
        user_prompt = build_segment_prompt(
            phase=segment.phase,
            context_summary=context.summary,
            event_labels=event_labels,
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

        raw = await self._call_llm(messages)
        return self._parse_response(raw, segment.start_ms)

    async def _call_llm(self, messages: list[dict]) -> str:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                self.url,
                headers=self.headers,
                json={
                    "model": settings.openrouter_model,
                    "messages": messages,
                    "max_tokens": 1024,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    def _parse_response(self, raw: str, segment_start_ms: int) -> list[ScriptLine]:
        """Parse LLM JSON response into ScriptLines."""
        # Try direct JSON parse
        try:
            lines_data = json.loads(raw)
        except json.JSONDecodeError:
            # Try extracting JSON array from response text
            match = re.search(r'\[.*\]', raw, re.DOTALL)
            if not match:
                _console.print(
                    f"[yellow]Warning:[/yellow] LLM returned unparseable response "
                    f"for segment at {segment_start_ms}ms — skipping"
                )
                return []
            try:
                lines_data = json.loads(match.group())
            except json.JSONDecodeError:
                _console.print(
                    f"[yellow]Warning:[/yellow] LLM JSON extraction failed "
                    f"for segment at {segment_start_ms}ms — skipping"
                )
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
                result.append(ScriptLine(caster=caster, text=text, game_time_ms=game_time_ms))
        return result

    async def generate_full_script(
        self,
        segments: list[NarrativeSegment],
        contexts: list[SegmentContext],
    ) -> Script:
        """Generate commentary for all segments concurrently."""
        tasks = [
            self.generate_segment_commentary(seg, ctx)
            for seg, ctx in zip(segments, contexts)
        ]
        results = await asyncio.gather(*tasks)
        script = Script()
        for lines in results:
            script.lines.extend(lines)
        script.lines.sort(key=lambda line: line.game_time_ms)
        return script

from __future__ import annotations

import json
import re

import httpx

from replaycaster.config import settings
from replaycaster.narration.prompts import PBP_SYSTEM, COLOR_SYSTEM, build_segment_prompt
from replaycaster.narration.script import Script, ScriptLine
from replaycaster.analysis.context import SegmentContext
from replaycaster.analysis.segments import NarrativeSegment


class CommentaryGenerator:
    def __init__(self):
        self.cf_url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{settings.cf_account_id}/ai/run/{settings.cf_model}"
        )
        self.headers = {"Authorization": f"Bearer {settings.cf_api_token}"}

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
                self.cf_url,
                headers=self.headers,
                json={"messages": messages, "max_tokens": 1024},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("result", {}).get("response", "")

    def _parse_response(self, raw: str, segment_start_ms: int) -> list[ScriptLine]:
        """Parse LLM JSON response into ScriptLines."""
        # Try direct JSON parse
        try:
            lines_data = json.loads(raw)
        except json.JSONDecodeError:
            # Try extracting JSON array from response text
            match = re.search(r'\[.*\]', raw, re.DOTALL)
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
                result.append(ScriptLine(caster=caster, text=text, game_time_ms=game_time_ms))
        return result

    async def generate_full_script(
        self,
        segments: list[NarrativeSegment],
        contexts: list[SegmentContext],
    ) -> Script:
        """Generate commentary for all segments and return a complete Script."""
        script = Script()
        for segment, ctx in zip(segments, contexts):
            lines = await self.generate_segment_commentary(segment, ctx)
            for line in lines:
                script.lines.append(line)
        script.lines.sort(key=lambda l: l.game_time_ms)
        return script

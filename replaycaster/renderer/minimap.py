from __future__ import annotations

from pathlib import Path

from pathlib import Path as _Path

from PIL import Image, ImageDraw, ImageFont

from replaycaster.config import settings
from replaycaster.narration.script import Script
from replaycaster.renderer.interpolation import PositionInterpolator
from replaycaster.renderer.overlay import draw_scoreboard, draw_subtitle
from replaycaster.riot.models import MatchDto, TimelineDto


def _load_minimap_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a small TrueType font for minimap labels."""
    font_paths = [
        settings.assets_dir / "fonts" / "DejaVuSans-Bold.ttf",
        settings.assets_dir / "fonts" / "Inter-Bold.ttf",
        _Path("/System/Library/Fonts/Helvetica.ttc"),
        _Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for font_path in font_paths:
        if font_path.exists():
            try:
                return ImageFont.truetype(str(font_path), 11)
            except (OSError, IOError):
                continue
    return ImageFont.load_default()


_MINIMAP_FONT = _load_minimap_font()


def map_to_pixel(x: int, y: int, size: int = 512) -> tuple[int, int]:
    """Convert Riot map coordinates to minimap pixel coordinates."""
    px = int(x * size / settings.map_x_max)
    py = int(size - (y * size / settings.map_y_max))  # Y-axis inverted
    return (max(0, min(size - 1, px)), max(0, min(size - 1, py)))


class MinimapRenderer:
    def __init__(
        self,
        match: MatchDto,
        interpolator: PositionInterpolator,
        output_dir: Path,
        timeline: TimelineDto | None = None,
        script: Script | None = None,
    ):
        self.match = match
        self.interpolator = interpolator
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.size = settings.minimap_size
        self.timeline = timeline
        self.script = script

        # Load minimap background or create a dark green placeholder
        minimap_path = settings.assets_dir / "minimap.png"
        if minimap_path.exists():
            self.bg = Image.open(minimap_path).resize((self.size, self.size))
        else:
            self.bg = Image.new("RGB", (self.size, self.size), (20, 40, 20))

    def render_frame(self, game_time_ms: int) -> Image.Image:
        """Render a single minimap frame at the given game time."""
        frame = self.bg.copy()
        draw = ImageDraw.Draw(frame)

        for participant in self.match.info.participants:
            pid = participant.participant_id
            x, y = self.interpolator.get_position(pid, game_time_ms)
            px, py = map_to_pixel(x, y, self.size)

            # Team colors
            if participant.team_id == 100:
                fill = (50, 120, 255)   # Blue
                outline = (30, 80, 200)
            else:
                fill = (255, 60, 60)    # Red
                outline = (200, 30, 30)

            # Draw champion dot
            radius = 8
            draw.ellipse(
                [px - radius, py - radius, px + radius, py + radius],
                fill=fill,
                outline=outline,
                width=2,
            )

            # Champion name label (full name, with dark outline for readability)
            name = participant.champion_name
            label_x = px + radius + 3
            label_y = py - 7
            try:
                # Dark outline
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        draw.text(
                            (label_x + dx, label_y + dy),
                            name,
                            fill=(0, 0, 0),
                            font=_MINIMAP_FONT,
                        )
                draw.text(
                    (label_x, label_y),
                    name,
                    fill=(255, 255, 255),
                    font=_MINIMAP_FONT,
                )
            except Exception:
                pass  # Font issues are non-fatal

        return frame

    def _get_kills_at(self, game_time_ms: int) -> tuple[int, int]:
        """Count blue/red kills up to a given game time from the timeline."""
        if not self.timeline:
            return 0, 0
        blue_kills = red_kills = 0
        for frame in self.timeline.info.frames:
            for event in frame.events:
                if event.timestamp > game_time_ms:
                    return blue_kills, red_kills
                if event.type == "CHAMPION_KILL":
                    killer = self.match.get_participant(event.killer_id)
                    if killer and killer.team_id == 100:
                        blue_kills += 1
                    elif killer:
                        red_kills += 1
        return blue_kills, red_kills

    def _get_active_subtitle(self, game_time_ms: int) -> tuple[str, str] | None:
        """Find the script line active at this game time, if any."""
        if not self.script:
            return None
        for line in self.script.lines:
            end_ms = line.game_time_ms + int(line.estimated_duration_s * 1000)
            if line.game_time_ms <= game_time_ms <= end_ms:
                return line.text, line.caster
        return None

    def render_all_frames(
        self, game_duration_ms: int, speed_multiplier: float = 1.0
    ) -> int:
        """Render all frames for the game. Returns the number of frames generated."""
        ms_per_frame = int(1000 / settings.fps * speed_multiplier)
        frame_count = 0

        for t in range(0, game_duration_ms, ms_per_frame):
            frame = self.render_frame(t)

            # Compose onto full canvas
            canvas = Image.new("RGB", (settings.output_width, settings.output_height), (15, 15, 25))
            # Place minimap on the left with padding
            canvas.paste(frame, (20, (settings.output_height - self.size) // 2))

            # Draw scoreboard overlay
            blue_kills, red_kills = self._get_kills_at(t)
            draw_scoreboard(canvas, self.match, blue_kills, red_kills, t // 1000)

            # Draw subtitle overlay if a commentary line is active
            subtitle = self._get_active_subtitle(t)
            if subtitle:
                text, caster = subtitle
                draw_subtitle(canvas, text, caster)

            canvas.save(self.output_dir / f"frame_{frame_count:06d}.png")
            frame_count += 1

        return frame_count

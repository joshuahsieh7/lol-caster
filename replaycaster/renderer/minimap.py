from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from replaycaster.config import settings
from replaycaster.renderer.interpolation import PositionInterpolator
from replaycaster.riot.models import MatchDto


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
    ):
        self.match = match
        self.interpolator = interpolator
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.size = settings.minimap_size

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

            # Champion name label
            name = participant.champion_name[:4]  # Abbreviate
            try:
                draw.text(
                    (px + radius + 2, py - 6),
                    name,
                    fill=(255, 255, 255),
                )
            except Exception:
                pass  # Font issues are non-fatal

        return frame

    def render_all_frames(
        self, game_duration_ms: int, speed_multiplier: float = 4.0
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

            canvas.save(self.output_dir / f"frame_{frame_count:06d}.png")
            frame_count += 1

        return frame_count

from __future__ import annotations

from PIL import Image, ImageDraw

from replaycaster.config import settings
from replaycaster.riot.models import MatchDto


def draw_scoreboard(
    canvas: Image.Image,
    match: MatchDto,
    blue_kills: int,
    red_kills: int,
    game_time_s: int,
) -> Image.Image:
    """Draw a scoreboard overlay on the right side of the canvas."""
    draw = ImageDraw.Draw(canvas)
    x_offset = settings.minimap_size + 60

    # Game time
    minutes = game_time_s // 60
    seconds = game_time_s % 60
    draw.text(
        (x_offset + 200, 30),
        f"{minutes}:{seconds:02d}",
        fill=(200, 200, 200),
    )

    # Kill score
    draw.text((x_offset + 100, 70), str(blue_kills), fill=(50, 120, 255))
    draw.text((x_offset + 200, 70), "vs", fill=(180, 180, 180))
    draw.text((x_offset + 300, 70), str(red_kills), fill=(255, 60, 60))

    # Team labels
    draw.text((x_offset + 80, 100), "BLUE", fill=(50, 120, 255))
    draw.text((x_offset + 280, 100), "RED", fill=(255, 60, 60))

    return canvas


def draw_subtitle(
    canvas: Image.Image,
    text: str,
    caster: str,
) -> Image.Image:
    """Draw a subtitle bar at the bottom of the canvas."""
    y = settings.output_height - 60

    # Draw semi-transparent background bar using an RGBA overlay
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.rectangle(
        [0, y - 10, settings.output_width, settings.output_height],
        fill=(0, 0, 0, 180),
    )
    canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB"))

    # Draw text on top
    draw = ImageDraw.Draw(canvas)
    prefix_color = (100, 180, 255) if caster == "pbp" else (255, 200, 100)
    prefix = "PLAY-BY-PLAY" if caster == "pbp" else "ANALYST"

    draw.text((20, y), f"[{prefix}]", fill=prefix_color)
    draw.text((180, y), text, fill=(255, 255, 255))

    return canvas

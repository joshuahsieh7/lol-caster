from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from replaycaster.config import settings
from replaycaster.riot.models import MatchDto


# Load a TrueType font for rendering
_FONT_DIR = settings.assets_dir / "fonts"


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a TrueType font, falling back to default if unavailable."""
    font_paths = [
        _FONT_DIR / "DejaVuSans-Bold.ttf",
        _FONT_DIR / "Inter-Bold.ttf",
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for font_path in font_paths:
        if font_path.exists():
            try:
                return ImageFont.truetype(str(font_path), size)
            except (OSError, IOError):
                continue
    return ImageFont.load_default()


_FONT_TEXT = _load_font(20)
_FONT_PREFIX = _load_font(16)
_FONT_SCORE = _load_font(28)
_FONT_TIME = _load_font(22)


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
        (x_offset + 180, 25),
        f"{minutes}:{seconds:02d}",
        fill=(220, 220, 220),
        font=_FONT_TIME,
    )

    # Kill score (larger font)
    draw.text((x_offset + 80, 65), str(blue_kills), fill=(50, 120, 255), font=_FONT_SCORE)
    draw.text((x_offset + 175, 65), "vs", fill=(180, 180, 180), font=_FONT_TEXT)
    draw.text((x_offset + 280, 65), str(red_kills), fill=(255, 60, 60), font=_FONT_SCORE)

    # Team labels
    draw.text((x_offset + 60, 100), "BLUE", fill=(50, 120, 255), font=_FONT_PREFIX)
    draw.text((x_offset + 260, 100), "RED", fill=(255, 60, 60), font=_FONT_PREFIX)

    return canvas


def _draw_text_with_outline(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    text: str,
    fill: tuple[int, int, int],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    outline_color: tuple[int, int, int] = (0, 0, 0),
    outline_width: int = 2,
) -> None:
    """Draw text with a dark outline for readability."""
    x, y = position
    # Draw outline
    for dx in range(-outline_width, outline_width + 1):
        for dy in range(-outline_width, outline_width + 1):
            if dx == 0 and dy == 0:
                continue
            draw.text((x + dx, y + dy), text, fill=outline_color, font=font)
    # Draw main text
    draw.text(position, text, fill=fill, font=font)


def draw_subtitle(
    canvas: Image.Image,
    text: str,
    caster: str,
) -> Image.Image:
    """Draw a subtitle bar at the bottom of the canvas with wrapping and outline."""
    # Wrap text to prevent overflow
    wrapped = textwrap.wrap(text, width=55)
    line_count = len(wrapped)
    line_height = 26
    bar_height = 20 + line_count * line_height

    y_start = settings.output_height - bar_height - 10

    # Draw semi-transparent background bar
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.rectangle(
        [0, y_start, settings.output_width, settings.output_height],
        fill=(0, 0, 0, 180),
    )
    canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB"))

    # Draw text on top
    draw = ImageDraw.Draw(canvas)
    prefix_color = (100, 180, 255) if caster == "pbp" else (255, 200, 100)
    prefix = "PBP" if caster == "pbp" else "ANALYST"

    # Draw caster prefix with outline
    _draw_text_with_outline(draw, (15, y_start + 8), f"[{prefix}]", prefix_color, _FONT_PREFIX)

    # Draw wrapped text lines with outline
    for i, line in enumerate(wrapped):
        y_pos = y_start + 8 + i * line_height
        _draw_text_with_outline(draw, (110, y_pos), line, (255, 255, 255), _FONT_TEXT)

    return canvas

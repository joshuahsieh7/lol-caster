"""Replay camera control and screen capture."""

from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from rich.console import Console
from rich.prompt import Prompt

from replaycaster.config import settings

_console = Console()

REPLAY_API = "https://127.0.0.1:2999"


async def wait_for_replay(timeout_s: int = 180) -> bool:
    """Wait for the replay game process to become available."""
    _console.print("  Waiting for replay to load...")
    for i in range(timeout_s):
        try:
            async with httpx.AsyncClient(verify=False, timeout=5.0) as client:
                resp = await client.get(f"{REPLAY_API}/liveclientdata/gamestats")
                if resp.status_code == 200:
                    _console.print("  Replay loaded!")
                    return True
        except (httpx.ConnectError, httpx.ReadError, httpx.ConnectTimeout):
            pass
        if i > 0 and i % 30 == 0:
            _console.print(f"  Still waiting... ({i}s)")
        await asyncio.sleep(1)
    return False


async def get_game_time() -> float:
    """Get the current game time in seconds from the replay API."""
    try:
        async with httpx.AsyncClient(verify=False, timeout=5.0) as client:
            resp = await client.get(f"{REPLAY_API}/liveclientdata/gamestats")
            if resp.status_code == 200:
                return resp.json().get("gameTime", 0.0)
    except (httpx.ConnectError, httpx.ReadError):
        pass
    return -1.0


def _find_league_window_id() -> int | None:
    """Find the League of Legends game window ID on macOS.

    The game spawns many same-owner offscreen windows (render targets, helpers).
    The real rendered game is the largest onscreen one.
    """
    info = _find_league_window_info()
    return info["window_id"] if info else None


def _find_league_window_info() -> dict | None:
    """Return {window_id, x, y, w, h} in logical points for the League game
    window, or None if not found.

    Prefers windows with the unique title "League of Legends (TM) Client" since
    that title only appears on the actual game render window. Falls back to
    the largest onscreen League-owned window (skipping the tiny phantom
    render-target windows the game also spawns).
    """
    try:
        import Quartz

        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID
        )
        titled = []
        onscreen_candidates = []
        for w in windows:
            name = w.get("kCGWindowOwnerName", "")
            if "league of legends" not in name.lower():
                continue
            b = w.get("kCGWindowBounds", {})
            width = int(b.get("Width", 0))
            height = int(b.get("Height", 0))
            if width < 800 or height < 600:
                continue
            title = w.get("kCGWindowName", "") or ""
            entry = (
                width * height,
                {
                    "window_id": int(w.get("kCGWindowNumber")),
                    "x": int(b.get("X", 0)),
                    "y": int(b.get("Y", 0)),
                    "w": width,
                    "h": height,
                },
            )
            if "league of legends (tm) client" in title.lower():
                titled.append(entry)
            elif w.get("kCGWindowIsOnscreen"):
                onscreen_candidates.append(entry)
        for bucket in (titled, onscreen_candidates):
            if bucket:
                bucket.sort(key=lambda c: c[0], reverse=True)
                return bucket[0][1]
    except ImportError:
        pass
    return None


def _display_backing_scale(display_id: int | None = None) -> float:
    """Backing scale factor for a display (2.0 on Retina, 1.0 otherwise).

    Pass a specific CGDisplay ID, or None for the main display.
    """
    try:
        import Quartz

        if display_id is None:
            display_id = Quartz.CGMainDisplayID()
        mode = Quartz.CGDisplayCopyDisplayMode(display_id)
        pix_w = Quartz.CGDisplayModeGetPixelWidth(mode)
        pts_w = Quartz.CGDisplayModeGetWidth(mode)
        if pts_w > 0:
            return pix_w / pts_w
    except Exception:
        pass
    return 1.0


def _find_window_display(window_x: int, window_y: int, window_w: int, window_h: int) -> dict | None:
    """Find which CGDisplay contains the window's center.

    Returns {"index": int, "display_id": int, "origin_x": int, "origin_y": int,
             "width": int, "height": int} where `index` is the display's index
    in the online display list (which maps to FFmpeg avfoundation's
    `Capture screen N` enumeration).
    """
    try:
        import Quartz

        max_displays = 16
        err, active, count = Quartz.CGGetOnlineDisplayList(
            max_displays, None, None
        )
        if err != 0 or count == 0:
            return None
        center_x = window_x + window_w // 2
        center_y = window_y + window_h // 2
        for idx, did in enumerate(active[:count]):
            bounds = Quartz.CGDisplayBounds(did)
            ox = int(bounds.origin.x)
            oy = int(bounds.origin.y)
            bw = int(bounds.size.width)
            bh = int(bounds.size.height)
            if ox <= center_x < ox + bw and oy <= center_y < oy + bh:
                return {
                    "index": idx,
                    "display_id": int(did),
                    "origin_x": ox,
                    "origin_y": oy,
                    "width": bw,
                    "height": bh,
                }
    except Exception:
        pass
    return None


def _can_screencapture_window(window_id: int) -> bool:
    """True if `screencapture -l` can read the window without -o.

    This succeeds only when the window is on the current Space and not occluded,
    which is also the condition under which avfoundation screen capture will
    show real game pixels.
    """
    try:
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            result = subprocess.run(
                ["screencapture", "-l", str(window_id), "-x", f.name],
                capture_output=True, timeout=5,
            )
            return result.returncode == 0 and Path(f.name).stat().st_size > 1024
    except Exception:
        return False


def _capture_window_jpeg(window_id: int, out_path: Path, quality: float = 0.85) -> bool:
    """Capture a window to a JPEG file via Core Graphics. Returns True on success."""
    try:
        import Quartz
        from CoreFoundation import CFURLCreateFromFileSystemRepresentation, kCFAllocatorDefault
    except ImportError:
        return False
    img = Quartz.CGWindowListCreateImage(
        Quartz.CGRectNull,
        Quartz.kCGWindowListOptionIncludingWindow,
        window_id,
        Quartz.kCGWindowImageBoundsIgnoreFraming,
    )
    if img is None:
        return False
    path_bytes = str(out_path).encode()
    url = CFURLCreateFromFileSystemRepresentation(
        kCFAllocatorDefault, path_bytes, len(path_bytes), False
    )
    dest = Quartz.CGImageDestinationCreateWithURL(url, "public.jpeg", 1, None)
    if dest is None:
        return False
    Quartz.CGImageDestinationAddImage(
        dest, img, {Quartz.kCGImageDestinationLossyCompressionQuality: quality}
    )
    return bool(Quartz.CGImageDestinationFinalize(dest))


def _find_screen_av_index(screen: int = 0) -> int:
    """Find the avfoundation video device index for a given screen.

    iPhone/Continuity cameras shift indices, so the screen isn't always at a fixed slot.
    """
    try:
        proc = subprocess.run(
            [settings.ffmpeg_bin, "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return screen + 1  # avfoundation default when only a builtin cam is present
    pattern = re.compile(rf"\[(\d+)\] Capture screen {screen}\b")
    for line in proc.stderr.splitlines():
        m = pattern.search(line)
        if m:
            return int(m.group(1))
    return screen + 1


async def capture_replay(
    output_path: Path,
    duration_s: int,
    fps: int = 30,
) -> Path:
    """Capture the League replay window.

    Dispatch order:
      1. avfoundation full-screen capture cropped to the window bounds —
         real 30fps, but requires the window to be on the current Space
         and not occluded.
      2. CoreGraphics frame-by-frame at ~10fps — works across Spaces but
         capture rate is limited by per-frame subprocess overhead.
      3. avfoundation full-screen (no crop) — last resort.
    """
    if not Path(settings.ffmpeg_bin).exists() and shutil.which(settings.ffmpeg_bin) is None:
        raise RuntimeError(
            f"FFmpeg not found at {settings.ffmpeg_bin}. Install with: brew install ffmpeg"
        )

    info = _find_league_window_info()

    if info is not None:
        window_id = info["window_id"]
        _console.print(f"  Found League window (ID: {window_id})")
        if _can_screencapture_window(window_id):
            _console.print(
                f"  [green]Window visible on current Space — using avfoundation @ {fps}fps[/green]"
            )
            return await _capture_window_avfoundation(info, output_path, duration_s, fps)
        _console.print(
            "  [yellow]Window not directly capturable (different Space?) — "
            "falling back to Core Graphics capture @ 10fps[/yellow]"
        )
        return await _capture_window_frames(window_id, output_path, duration_s, fps)
    else:
        _console.print(
            "  [yellow]League window not found — using full screen capture.[/yellow]\n"
            "  Keep League in the foreground."
        )
        return await _capture_fullscreen(output_path, duration_s, fps)


async def _capture_window_avfoundation(
    info: dict,
    output_path: Path,
    duration_s: int,
    fps: int,
) -> Path:
    """Capture a specific window region at native FPS via FFmpeg avfoundation.

    Detects which display the window is on (handles multi-monitor setups
    where the window has negative or large positive global coordinates),
    captures that display's avfoundation device, and crops to the window's
    physical-pixel bounds RELATIVE TO that display's origin.
    """
    display = await asyncio.to_thread(
        _find_window_display, info["x"], info["y"], info["w"], info["h"]
    )
    if display is None:
        # Fallback: assume primary display, crop with global coords (will be
        # wrong on multi-monitor but matches old behavior).
        screen_idx = 0
        local_x = info["x"]
        local_y = info["y"]
        display_id = None
    else:
        screen_idx = display["index"]
        local_x = info["x"] - display["origin_x"]
        local_y = info["y"] - display["origin_y"]
        display_id = display["display_id"]

    av_index = await asyncio.to_thread(_find_screen_av_index, screen_idx)
    scale = _display_backing_scale(display_id)
    x_px = max(0, int(local_x * scale))
    y_px = max(0, int(local_y * scale))
    w_px = int(info["w"] * scale)
    h_px = int(info["h"] * scale)
    # libx264 requires even dimensions for yuv420p
    if w_px % 2:
        w_px -= 1
    if h_px % 2:
        h_px -= 1

    cmd = [
        settings.ffmpeg_bin, "-y",
        "-f", "avfoundation",
        "-framerate", str(fps),
        "-capture_cursor", "0",
        "-i", f"{av_index}:none",
        "-t", str(duration_s),
        "-vf", f"crop={w_px}:{h_px}:{x_px}:{y_px}",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        str(output_path),
    ]
    _console.print(
        f"  Recording ({duration_s}s at {fps}fps, display {screen_idx} "
        f"av-idx {av_index}, crop {w_px}x{h_px} @ {x_px},{y_px})..."
    )
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(
            f"avfoundation capture failed:\n{stderr.decode(errors='replace')[-800:]}"
        )
    _console.print(f"  Capture saved to {output_path}")
    return output_path


async def _capture_window_frames(
    window_id: int,
    output_path: Path,
    duration_s: int,
    fps: int,
) -> Path:
    """Capture a specific window frame-by-frame via Core Graphics.

    Works while the window is on another macOS Space. The output video's
    duration matches wall-clock recording time (frames are stamped at the
    measured average rate) so it stays in sync with externally-timed audio.
    """
    capture_fps = min(fps, 10)
    frames_dir = Path(tempfile.mkdtemp())
    frame_interval = 1.0 / capture_fps
    frame_count = 0

    _console.print(f"  Recording ({duration_s}s, target {capture_fps}fps)...")

    try:
        loop = asyncio.get_event_loop()
        start_time = loop.time()
        last_log = start_time
        while (loop.time() - start_time) < duration_s:
            frame_path = frames_dir / f"frame_{frame_count:06d}.jpg"
            ok = await asyncio.to_thread(_capture_window_jpeg, window_id, frame_path)
            if not ok:
                _console.print("  [yellow]Window lost — stopping capture[/yellow]")
                break

            frame_count += 1
            now = loop.time()
            if now - last_log >= 30:
                _console.print(f"  {int(now - start_time)}s / {duration_s}s captured...")
                last_log = now

            next_frame_time = start_time + frame_count * frame_interval
            sleep_time = next_frame_time - loop.time()
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

        elapsed = loop.time() - start_time

        if frame_count == 0:
            raise RuntimeError("No frames captured — window disappeared before recording started.")

        actual_fps = frame_count / elapsed if elapsed > 0 else capture_fps
        _console.print(
            f"  Captured {frame_count} frames in {elapsed:.1f}s "
            f"({actual_fps:.1f}fps), encoding video..."
        )

        cmd = [
            settings.ffmpeg_bin, "-y",
            "-framerate", f"{actual_fps:.4f}",
            "-i", str(frames_dir / "frame_%06d.jpg"),
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-r", str(fps),
            str(output_path),
        ]
        result = await asyncio.to_thread(
            subprocess.run, cmd, capture_output=True, text=True
        )
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg encode failed: {result.stderr[:300]}")

        _console.print(f"  Capture saved to {output_path}")
        return output_path

    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)


async def _capture_fullscreen(
    output_path: Path,
    duration_s: int,
    fps: int,
) -> Path:
    """Full-screen capture using FFmpeg avfoundation. Requires foreground."""
    av_index = await asyncio.to_thread(_find_screen_av_index, 0)
    cmd = [
        settings.ffmpeg_bin, "-y",
        "-f", "avfoundation",
        "-framerate", str(fps),
        "-capture_cursor", "0",
        "-i", f"{av_index}:none",
        "-t", str(duration_s),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        str(output_path),
    ]

    _console.print(f"  Screen capture started (avfoundation device {av_index}, {duration_s}s)...")
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    await proc.communicate()

    _console.print(f"  Capture saved to {output_path}")
    return output_path


async def run_capture(
    game_id: int,
    output_path: Path,
    duration_s: int = 0,
    game_duration_s: int = 0,
) -> Path:
    """Full capture flow: launch replay, prompt user, record."""
    from replaycaster.replay.lcu import LCUClient

    # Connect to League client and launch replay
    lcu = LCUClient()
    lcu.download_replay(game_id)
    lcu.watch_replay(game_id)

    # Wait for replay to load
    if not await wait_for_replay(timeout_s=180):
        raise RuntimeError(
            "Replay failed to load within 180 seconds. "
            "Make sure the League game (not just the client) is installed."
        )

    # Give it a moment to fully initialize
    await asyncio.sleep(3)

    # Prompt user to set up their screen
    _console.print(
        "\n[bold yellow]Setup:[/bold yellow] Move the League replay window to "
        "a separate desktop (swipe up with 3 fingers → drag window to new space). "
        "You can then work on your main desktop while it records."
    )
    Prompt.ask("[bold]Press Enter when ready to start recording[/bold]")

    # Determine capture duration
    capture_duration = duration_s or game_duration_s or 300

    # Capture
    return await capture_replay(output_path, capture_duration)

from __future__ import annotations

import numpy as np
from scipy.interpolate import interp1d

from replaycaster.riot.models import TimelineDto


class PositionInterpolator:
    """Interpolate champion positions between 60s timeline frames."""

    def __init__(self, timeline: TimelineDto, num_participants: int = 10):
        self.num_participants = num_participants
        self._x_interps: dict[int, interp1d] = {}
        self._y_interps: dict[int, interp1d] = {}
        self._build(timeline)

    def _build(self, timeline: TimelineDto):
        # Collect timestamps and positions per participant
        positions: dict[int, list[tuple[int, int, int]]] = {}  # pid -> [(t, x, y)]

        for frame in timeline.info.frames:
            for pid_str, pf in frame.participant_frames.items():
                pid = pf.participant_id
                positions.setdefault(pid, []).append(
                    (frame.timestamp, pf.position.x, pf.position.y)
                )

        for pid, pts in positions.items():
            if len(pts) < 2:
                continue
            times = np.array([p[0] for p in pts], dtype=float)
            xs = np.array([p[1] for p in pts], dtype=float)
            ys = np.array([p[2] for p in pts], dtype=float)

            kind = "cubic" if len(pts) >= 4 else "linear"
            self._x_interps[pid] = interp1d(
                times, xs, kind=kind, fill_value="extrapolate"
            )
            self._y_interps[pid] = interp1d(
                times, ys, kind=kind, fill_value="extrapolate"
            )

    def get_position(self, participant_id: int, time_ms: int) -> tuple[int, int]:
        """Get interpolated (x, y) position for a participant at a given game time."""
        if participant_id not in self._x_interps:
            return (0, 0)
        x = int(self._x_interps[participant_id](time_ms))
        y = int(self._y_interps[participant_id](time_ms))
        return (x, y)

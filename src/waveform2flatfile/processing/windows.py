"""Noise and signal windows for the signal-to-noise ratio.

Two methods, chosen by `[processing] snr_window`:

- "distance" (Altindal, `calc_window_duration` and `signal_noise_ratio` in
  `waveform_processing/process_wf.py`): window length from the hypocentral
  distance, noise before and signal after a point shortly ahead of P;
- "energy" (Bindi, stream2segment `sn_split` with a 2-element window): the
  signal window spans a range of the cumulative energy after P, the noise
  window has the same length and ends where the signal search starts. One
  window is computed per record from the summed energy of both horizontals.

Both return equal-length noise and signal windows. `clip_to_record` then
shortens them where the record is too short.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from obspy import Stream, UTCDateTime

from waveform2flatfile.config.schema import (
    DistanceWindowConfig,
    EnergyWindowConfig,
    ProcessingConfig,
)
from waveform2flatfile.processing.quality import HORIZONTALS, RecordRejected

MIN_WINDOW_SECONDS = 5.0
"""Records whose noise or signal window is shorter than this (s) are rejected."""


@dataclass(frozen=True, slots=True)
class Windows:
    """Noise and signal windows of one record (absolute times)."""

    noise_start: UTCDateTime
    noise_end: UTCDateTime
    signal_start: UTCDateTime
    signal_end: UTCDateTime

    @property
    def noise_duration(self) -> float:
        """Noise window length (s)."""
        return self.noise_end - self.noise_start

    @property
    def signal_duration(self) -> float:
        """Signal window length (s)."""
        return self.signal_end - self.signal_start


def window_duration(rhypo: float, cfg: DistanceWindowConfig) -> float:
    """`before` + Rhypo / `lg_vel` + `after` (s), rounded up, clipped to [min, max]."""
    dur = math.ceil(cfg.before + rhypo / cfg.lg_vel + cfg.after)
    return float(min(max(dur, cfg.min_duration), cfg.max_duration))


def distance_windows(
    stream: Stream, p_time: UTCDateTime, rhypo: float, cfg: DistanceWindowConfig
) -> Windows:
    """Noise [P - before - dur, P - before], signal [P - before, P - before + dur]."""
    if rhypo is None or not math.isfinite(rhypo):
        raise RecordRejected("hypocentral distance unknown: cannot set the SNR windows")
    dur = window_duration(rhypo, cfg)
    pivot = p_time - cfg.before
    return Windows(pivot - dur, pivot, pivot, pivot + dur)


def energy_windows(
    stream: Stream, p_time: UTCDateTime, rhypo: float, cfg: EnergyWindowConfig
) -> Windows:
    """Signal = `energy_range` of the summed horizontal energy after P + shift.

    The noise window has the signal's length and ends at P + shift.
    """
    pivot = p_time + cfg.arrival_shift
    parts = [
        tr.slice(starttime=pivot).data for tr in stream if tr.stats.channel[-1] in HORIZONTALS
    ]
    if not parts or min(len(p) for p in parts) < 2:
        raise RecordRejected("no data after the P arrival")
    npts = min(len(p) for p in parts)
    energy = np.cumsum(sum(np.asarray(p[:npts], dtype=float) ** 2 for p in parts))
    if not energy[-1] > 0:
        raise RecordRejected("no energy after the P arrival")
    energy /= energy[-1]
    delta = stream[0].stats.delta
    start = stream[0].slice(starttime=pivot).stats.starttime
    i0, i1 = np.searchsorted(energy, cfg.energy_range)
    i1 = min(i1, npts - 1)
    s0, s1 = start + i0 * delta, start + i1 * delta
    return Windows(pivot - (s1 - s0), pivot, s0, s1)


WINDOW_METHODS: dict[str, Callable[..., Windows]] = {
    "distance": distance_windows,
    "energy": energy_windows,
}
"""`[processing] snr_window` value -> window function."""


def snr_windows(
    stream: Stream, p_time: UTCDateTime, rhypo: float, cfg: ProcessingConfig
) -> Windows:
    """Windows by the configured method, clipped to the record.

    Parameters:

    - `stream`: the record, rotated to Z/N/E.
    - `p_time`: the P arrival.
    - `rhypo`: hypocentral distance (km), needed by the "distance" method.
    - `cfg`: `[processing]`; `cfg.snr_window` selects the method.

    Raises `RecordRejected` if a window is shorter than `MIN_WINDOW_SECONDS`.
    """
    sub_cfg = cfg.distance_window if cfg.snr_window == "distance" else cfg.energy_window
    windows = WINDOW_METHODS[cfg.snr_window](stream, p_time, rhypo, sub_cfg)
    start = max(tr.stats.starttime for tr in stream)
    end = min(tr.stats.endtime for tr in stream)
    return clip_to_record(windows, start, end)


def clip_to_record(windows: Windows, start: UTCDateTime, end: UTCDateTime) -> Windows:
    """Shorten the windows to the record span [start, end].

    Raises `RecordRejected` if the noise or signal window is then shorter
    than `MIN_WINDOW_SECONDS`.
    """
    clipped = Windows(
        max(windows.noise_start, start),
        min(windows.noise_end, end),
        max(windows.signal_start, start),
        min(windows.signal_end, end),
    )
    if clipped.noise_duration < MIN_WINDOW_SECONDS:
        raise RecordRejected(
            f"pre-event noise window too short ({max(clipped.noise_duration, 0):.1f} s)"
        )
    if clipped.signal_duration < MIN_WINDOW_SECONDS:
        raise RecordRejected(f"signal window too short ({max(clipped.signal_duration, 0):.1f} s)")
    return clipped

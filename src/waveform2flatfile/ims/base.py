"""Intensity measure protocol and registry."""

from __future__ import annotations

from typing import Protocol

import numba
import numpy as np
from obspy import Stream
from scipy.constants import g
from scipy.integrate import cumulative_trapezoid

from waveform2flatfile.config.schema import IntensityMeasureConfig
from waveform2flatfile.registry import Registry


def get_velocity_displacement(
    time_step: float,
    acceleration: np.ndarray,
    units: str = "cm/s/s",
) -> tuple[np.ndarray, np.ndarray]:
    """
    Returns the velocity and displacment time series using simple integration
    :param float time_step:
        Time-series time-step (s)
    :param numpy.ndarray acceleration:
        Acceleration time-history
    :returns:
        velocity - Velocity Time series (cm/s)
        displacement - Displacement Time series (cm)
    """
    if units in ("cm/s/s", "cm/s**2", "cm/s^2"):
        cvt = 1.0
    elif units in ("m/s/s", "m/s**2", "m/s^2"):
        cvt = 100.0
    elif units in ("g",):
        cvt = 100.0 * g
    else:
        raise ValueError(f"Units {units} not recognised")
    velocity = time_step * cumulative_trapezoid(acceleration * cvt, initial=0.0)
    displacement = time_step * cumulative_trapezoid(velocity, initial=0.0)
    return velocity, displacement


@numba.njit
def rotated_peaks(x_ew: np.ndarray, x_ns: np.ndarray, theta: np.ndarray) -> np.ndarray:
    """Peak of |x_ew cos(t) + x_ns sin(t)| over time, for every angle t.

    `x_ew`, `x_ns`: arrays of shape (n_samples, n_quantities), e.g. one column
    per oscillator period. Returns shape (n_angles, n_quantities). Loops
    instead of building a rotated copy per angle, so memory stays at the size
    of the inputs.
    """
    n_samples, n_quantities = x_ew.shape
    cos_t = np.cos(theta)
    sin_t = np.sin(theta)
    peaks = np.zeros((theta.size, n_quantities))
    for k in range(n_samples):
        for j in range(n_quantities):
            a = x_ew[k, j]
            b = x_ns[k, j]
            for i in range(theta.size):
                value = abs(a * cos_t[i] + b * sin_t[i])
                if value > peaks[i, j]:
                    peaks[i, j] = value
    return peaks


class IntensityMeasure(Protocol):
    """Computes one group of flatfile columns from a processed record.

    `stream` holds the processed horizontal (and vertical) components in
    acceleration, already rotated to E, N, Z.
    """

    def columns(self, cfg: IntensityMeasureConfig) -> list[str]:
        """Flatfile column names this measure produces, in order."""
        ...

    def compute(self, stream: Stream, cfg: IntensityMeasureConfig) -> dict[str, float]:
        """Return a mapping column name -> value for every name in `columns`."""
        ...


INTENSITY_MEASURES: Registry[IntensityMeasure] = Registry("intensity measure")

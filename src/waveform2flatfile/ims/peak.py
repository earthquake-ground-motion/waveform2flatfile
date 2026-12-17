"""PGA (cm/s^2) and PGV (cm/s), RotD50."""

from __future__ import annotations

import numpy as np
from obspy import Stream

from waveform2flatfile.config.schema import IntensityMeasureConfig
from waveform2flatfile.ims.base import INTENSITY_MEASURES, get_velocity_displacement, rotated_peaks
from waveform2flatfile.processing.prepare import horizontal_components


def get_peak_values_for_pair(theta, acceleration_x, acceleration_y, time_step) -> list:
    """Peak values (PGA, PGV and PGD) of a horizontal pair rotated to one angle.

    Parameters:

    - `theta`: angle of rotation (radians).
    - `acceleration_x`: acceleration of the first horizontal component (cm/s²).
    - `acceleration_y`: acceleration of the second horizontal component (cm/s²).
    - `time_step`: time step (s), common to both components.

    Returns `[PGA, PGV, PGD]` in cm/s², cm/s and cm.
    """
    arot = acceleration_x * np.cos(theta) + acceleration_y * np.sin(theta)
    vrot, drot = get_velocity_displacement(time_step, arot)
    return [np.max(np.fabs(arot)), np.max(np.fabs(vrot)), np.max(np.fabs(drot))]


def get_peak_values_rotdpp(stream: Stream, percentile: float):
    """RotDpp peak acceleration, velocity and displacement (Boore, 2010).

    The two horizontals are rotated through the non-redundant angles 0-179°
    in 1° steps; at each angle the peak is taken, and the `percentile` of
    those peaks is returned (50 for RotD50).

    Parameters:

    - `stream`: processed record (see `waveform2flatfile.processing.prepare`).
    - `percentile`: percentile over the angles, 0-100.

    Returns an array `[PGA, PGV, PGD]` in cm/s², cm/s and cm.
    """
    acceleration_ew, acceleration_ns, time_step = horizontal_components(stream)
    theta_set = np.radians(np.arange(0.0, 180.0, 1.0))
    v_ew, d_ew = get_velocity_displacement(time_step, acceleration_ew)
    v_ns, d_ns = get_velocity_displacement(time_step, acceleration_ns)
    x_ew = np.column_stack([acceleration_ew, v_ew, d_ew])
    x_ns = np.column_stack([acceleration_ns, v_ns, d_ns])
    return np.percentile(rotated_peaks(x_ew, x_ns, theta_set), percentile, axis=0)


class PeakRotD50:
    """Columns `PGA` (cm/s²) and `PGV` (cm/s), RotD50 (or the configured
    `sdrot_percentile`). Registered as "peak_rotd50"."""

    def columns(self, cfg: IntensityMeasureConfig) -> list[str]:
        """`["PGA", "PGV"]`."""
        return ["PGA", "PGV"]

    def compute(self, stream: Stream, cfg: IntensityMeasureConfig) -> dict[str, float]:
        """PGA and PGV of the processed record."""
        pga, pgv, _ = tuple(get_peak_values_rotdpp(stream, percentile=cfg.sdrot_percentile))
        return {"PGA": pga, "PGV": pgv}


INTENSITY_MEASURES.register("peak_rotd50")(PeakRotD50())

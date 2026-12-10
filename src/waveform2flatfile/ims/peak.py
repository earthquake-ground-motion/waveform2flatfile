"""PGA (cm/s^2) and PGV (cm/s), RotD50."""

from __future__ import annotations

import numpy as np
from obspy import Stream

from waveform2flatfile.config.schema import IntensityMeasureConfig
from waveform2flatfile.ims.base import INTENSITY_MEASURES, get_velocity_displacement, rotated_peaks
from waveform2flatfile.processing.prepare import horizontal_components


def get_peak_values_for_pair(theta, acceleration_x, acceleration_y, time_step) -> list:
    """Returns the peak values (PGA, PGV and PGD) for a resolved horizontal pair of
    acceleration time series rotate to a particular angle.

    Args:
        theta: Angle of rotation (in radians)
        acceleration_x: Acceleration time series of the first horizontal component
        acceleration_x: Acceleration time series of the second horizontal component
        time_step: Time step (must be common to both components)

    Returns:
        List of [PGA, PGV, PGD]
    """
    arot = acceleration_x * np.cos(theta) + acceleration_y * np.sin(theta)
    vrot, drot = get_velocity_displacement(time_step, arot)
    return [np.max(np.fabs(arot)), np.max(np.fabs(vrot)), np.max(np.fabs(drot))]


def get_peak_values_rotdpp(stream: Stream, percentile: float):
    """Returns the percentile of the peak values of the horizontal time series rotated through
    all non-redundant angles, according to the RotDpp definition of Boore (2010)
    """
    acceleration_ew, acceleration_ns, time_step = horizontal_components(stream)
    theta_set = np.radians(np.arange(0.0, 180.0, 1.0))
    v_ew, d_ew = get_velocity_displacement(time_step, acceleration_ew)
    v_ns, d_ns = get_velocity_displacement(time_step, acceleration_ns)
    x_ew = np.column_stack([acceleration_ew, v_ew, d_ew])
    x_ns = np.column_stack([acceleration_ns, v_ns, d_ns])
    return np.percentile(rotated_peaks(x_ew, x_ns, theta_set), percentile, axis=0)


class PeakRotD50:
    def columns(self, cfg: IntensityMeasureConfig) -> list[str]:
        return ["PGA", "PGV"]

    def compute(self, stream: Stream, cfg: IntensityMeasureConfig) -> dict[str, float]:
        pga, pgv, _ = tuple(get_peak_values_rotdpp(stream, percentile=cfg.sdrot_percentile))
        return {"PGA": pga, "PGV": pgv}


INTENSITY_MEASURES.register("peak_rotd50")(PeakRotD50())

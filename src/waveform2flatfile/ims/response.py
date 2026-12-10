"""Displacement response spectrum Sd(T) in cm, RotD50."""

from __future__ import annotations

import numba
import numpy as np
from obspy import Stream

from waveform2flatfile.config.schema import DEFAULT_SD_PERIODS, IntensityMeasureConfig
from waveform2flatfile.flatfile.columns import spectral_columns
from waveform2flatfile.ims.base import INTENSITY_MEASURES, rotated_peaks
from waveform2flatfile.processing.prepare import horizontal_components


@numba.njit
def get_sdof_time_series_fast(acceleration, periods, damping, d_t):
    """Implements Nigam and Jennings algoritm to predict the timeseries response of a
    single degree of freedom (SDOF) oscillator in a numbafied manner

    Args:
        acceleration: Acceleration timeseries
        periods: Spectral target periods of SDOF oscillator
        damping: Damping of SDOF oscillator (fraction)
        d_t: Timestep (s)

    Returns:
        x: [Acceleration, Velocity, Displacement] timeseries
        omega: (2 * pi) / T
    """
    # Instantiate the SDOF response array as a 3D array [len(accel), len(periods), 3]
    # where the three dimensions are acceleration, velocity and displacement respectively
    assert (damping >= 0.0) and (damping <= 1.0), "Damping must be in range [0.0, 1.0]"
    num_steps = acceleration.shape[0]
    num_per = periods.shape[0]
    x = np.zeros((num_steps, num_per, 3), dtype=numba.float64)

    omega = (2.0 * np.pi) / periods
    omega2 = omega**2.0
    omega3 = omega**3.0
    omega_d = omega * np.sqrt(1.0 - (damping**2.0))

    f1 = (2.0 * damping) / (omega3 * d_t)
    f2 = 1.0 / omega2
    f3 = damping * omega
    f4 = 1.0 / omega_d
    f5 = f3 * f4
    f6 = 2.0 * f3
    e = np.exp(-f3 * d_t)
    s = np.sin(omega_d * d_t)
    c = np.cos(omega_d * d_t)
    g1 = e * s
    g2 = e * c
    h1 = (omega_d * g2) - (f3 * g1)
    h2 = (omega_d * g1) + (f3 * g2)
    for k in range(num_steps - 1):
        dug = acceleration[k + 1] - acceleration[k]
        z_1 = f2 * dug
        z_2 = f2 * acceleration[k]
        z_3 = f1 * dug
        z_4 = z_1 / d_t
        if not k:
            b_val = z_2 - z_3
            a_val = (f5 * b_val) + (f4 * z_4)
        else:
            b_val = x[k - 1, :, 2] + z_2 - z_3
            a_val = f4 * x[k - 1, :, 1] + (f5 * b_val + f4 * z_4)
        x[k, :, 2] = (a_val * g1) + (b_val * g2) + z_3 - z_2 - z_1
        x[k, :, 1] = (a_val * h1) - (b_val * h2) - z_4
        x[k, :, 0] = (-f6 * x[k, :, 1]) - (omega2 * x[k, :, 2])
    return x, omega


def get_displacement_response_spectrum(
    acceleration: np.ndarray,
    time_step: float,
    periods: np.ndarray = DEFAULT_SD_PERIODS,
    damping: float = 0.05,
):
    """Returns the simple displacement response spectrum given an acceleration time series

    Args:
        acceleration: Acceleration time series
        time_step: Time-step of time series (in second)
        periods: List of periods for the response spectrum
        damping: Response spectrum fractional damping
    """
    x, omega = get_sdof_time_series_fast(
        acceleration=acceleration, periods=periods, damping=damping, d_t=time_step
    )
    xmax = np.max(np.fabs(x), axis=0)
    return xmax[:, 2]


def _get_basic_response_spectrum_for_angle(
    theta: float,
    acceleration_x: np.ndarray,
    acceleration_y: np.ndarray,
    time_step: float,
    periods: np.ndarray = DEFAULT_SD_PERIODS,
    damping: float = 0.05,
):
    """
    Returns the displacement response spectrum for the rotated combined time-series
    according to the definition of Boore (2010)

    Args:
        theta: Angle of rotation in radians
        acceleration_x: First horizontal component acceleration time series
        acceleration_y: Second horizontal component acceleration time series
        time_step: Time step (in s) - must be equal for both time series
        periods: Set of periods for the response spectrum
        damping: Response spectrum fractional damping
    """
    arot = acceleration_x * np.cos(theta) + acceleration_y * np.sin(theta)
    return get_displacement_response_spectrum(arot, time_step, periods, damping)


def get_rotdpp_Sd(
    stream: Stream,
    periods: np.ndarray = DEFAULT_SD_PERIODS,
    damping: float = 0.05,
    percentile: float = 50.0,
) -> np.ndarray:
    """Returns the rotational displacement response spectrum for a given percentile (RotDpp)
    over all non-redundant angles according to the definition of Boore (2010)

    Args:
        stream: Obspy Stream object. Must be in terms of acceleration in cm/s/s and trimmed
                to equal length
        periods: List of periods for the response spectrum
        damping: Fractional damping (default = 0.05)
        percentile: The required percentile of damping (default = 50.0)

    Returns:
        RotDpp displacement spectrum (cm)
    """
    acceleration_ew, acceleration_ns, time_step = horizontal_components(stream)
    periods = np.asarray(periods, dtype=float)
    x_ew, _ = get_sdof_time_series_fast(acceleration_ew, periods, damping, time_step)
    x_ns, _ = get_sdof_time_series_fast(acceleration_ns, periods, damping, time_step)
    d_ew = np.ascontiguousarray(x_ew[:, :, 2])
    d_ns = np.ascontiguousarray(x_ns[:, :, 2])
    theta_set = np.radians(np.arange(0.0, 180.0, 1.0))
    return np.percentile(rotated_peaks(d_ew, d_ns, theta_set), percentile, axis=0)


class DisplacementSpectrumRotD50:
    def columns(self, cfg: IntensityMeasureConfig) -> list[str]:
        return spectral_columns("Sd", cfg.sd_periods.values)

    def compute(self, stream: Stream, cfg: IntensityMeasureConfig) -> dict[str, float]:
        sdrotdpp = get_rotdpp_Sd(
            stream,
            np.asarray(cfg.sd_periods.values),
            damping=cfg.damping,
            percentile=cfg.sdrot_percentile,
        )
        return dict(zip(self.columns(cfg), sdrotdpp, strict=True))


INTENSITY_MEASURES.register("sd_rotd50")(DisplacementSpectrumRotD50())

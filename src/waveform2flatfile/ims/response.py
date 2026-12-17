r"""Displacement response spectrum Sd(T) in cm, RotD50.

For each period $T$ the displacement $u_\theta(t; T)$ of a damped
single-degree-of-freedom oscillator (Nigam & Jennings) is computed for the
two horizontals and combined at each angle $\theta$:

$$
\mathrm{Sd}_{\mathrm{RotD}pp}(T) = \operatorname{percentile}_{pp}
\left\lbrace \max_t \left| u_{EW}(t; T)\cos\theta + u_{NS}(t; T)\sin\theta \right|
: \theta = 0°, 1°, \ldots, 179° \right\rbrace
$$

with $pp$ = `[intensity_measures] sdrot_percentile` (50) and the damping
`[intensity_measures] damping` (5 %). Pseudo-spectral acceleration follows as
$\mathrm{PSA} = (2\pi/T)^2\,\mathrm{Sd}$.
"""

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
    """Response of SDOF oscillators to `acceleration` (Nigam & Jennings, numba).

    Parameters:

    - `acceleration`: acceleration time series.
    - `periods`: oscillator periods (s), a numpy array.
    - `damping`: damping ratio, 0-1.
    - `d_t`: time step (s).

    Returns `(x, omega)`: `x` of shape (n_samples, n_periods, 3) holds the
    acceleration, velocity and displacement responses; `omega` = 2π / T.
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
    periods: np.ndarray | None = None,
    damping: float = 0.05,
):
    """Displacement response spectrum of one acceleration time series.

    Parameters:

    - `acceleration`: acceleration time series.
    - `time_step`: time step (s).
    - `periods`: oscillator periods (s); None for
      `waveform2flatfile.config.schema.DEFAULT_SD_PERIODS`.
    - `damping`: damping ratio.

    Returns the peak displacement per period, in the units of
    `acceleration` × s².
    """
    if periods is None:
        periods = np.asarray(DEFAULT_SD_PERIODS)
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
    periods: np.ndarray | None = None,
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
    periods: np.ndarray | None = None,
    damping: float = 0.05,
    percentile: float = 50.0,
) -> np.ndarray:
    """RotDpp displacement response spectrum over the non-redundant angles (Boore, 2010).

    Parameters:

    - `stream`: processed record: acceleration in cm/s², components of equal
      length (see `waveform2flatfile.processing.prepare`).
    - `periods`: oscillator periods (s); None for
      `waveform2flatfile.config.schema.DEFAULT_SD_PERIODS`.
    - `damping`: damping ratio (default 0.05).
    - `percentile`: percentile over the rotation angles (default 50, RotD50).

    Returns the RotDpp displacement spectrum (cm), one value per period.
    """
    acceleration_ew, acceleration_ns, time_step = horizontal_components(stream)
    if periods is None:
        periods = DEFAULT_SD_PERIODS
    periods = np.asarray(periods, dtype=float)
    x_ew, _ = get_sdof_time_series_fast(acceleration_ew, periods, damping, time_step)
    x_ns, _ = get_sdof_time_series_fast(acceleration_ns, periods, damping, time_step)
    d_ew = np.ascontiguousarray(x_ew[:, :, 2])
    d_ns = np.ascontiguousarray(x_ns[:, :, 2])
    theta_set = np.radians(np.arange(0.0, 180.0, 1.0))
    return np.percentile(rotated_peaks(d_ew, d_ns, theta_set), percentile, axis=0)


class DisplacementSpectrumRotD50:
    """Columns `Sd(<T>)` (cm), RotD50, at `[intensity_measures] sd_periods`.
    Registered as "sd_rotd50"."""

    def columns(self, cfg: IntensityMeasureConfig) -> list[str]:
        """One `Sd(<T>)` column per period."""
        return spectral_columns("Sd", cfg.sd_periods.values)

    def compute(self, stream: Stream, cfg: IntensityMeasureConfig) -> dict[str, float]:
        """Sd of the processed record."""
        sdrotdpp = get_rotdpp_Sd(
            stream,
            np.asarray(cfg.sd_periods.values),
            damping=cfg.damping,
            percentile=cfg.sdrot_percentile,
        )
        return dict(zip(self.columns(cfg), sdrotdpp, strict=True))


INTENSITY_MEASURES.register("sd_rotd50")(DisplacementSpectrumRotD50())

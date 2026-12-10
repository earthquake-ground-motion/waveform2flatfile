# %% [markdown]
# # RotDpp by rotating the oscillator responses
#
# RotDpp (Boore, 2010) rotates the two horizontal components through the
# non-redundant angles 0-179 degrees, takes the peak of each rotated
# quantity, and takes the pp-th percentile over the angles.
#
# The oscillator (and the integration to velocity and displacement) is
# linear. Rotating the input therefore gives the same result as rotating the
# output:
#
#     response(a_EW cos(t) + a_NS sin(t)) = response(a_EW) cos(t) + response(a_NS) sin(t)
#
# So the SDOF response is computed only twice (EW and NS), with your
# Nigam & Jennings implementation, and the rotation is applied to those two
# responses. That is 2 oscillator runs instead of 180, and no process pool.
#
# This notebook implements it, then checks it against the angle-by-angle
# approach of `ims/response.py` and `ims/peak.py` on one trial record.
#
# ```console
# uv run --group explore jupyter lab examples/notebooks/rotd_by_rotating_responses.py
# ```

# %%
import time
from pathlib import Path

import numba
import numpy as np
from sqlalchemy import create_engine
from stream2segment.process import get_segments

from waveform2flatfile.config.schema import DEFAULT_SD_PERIODS
from waveform2flatfile.ims.base import get_velocity_displacement
from waveform2flatfile.ims.peak import get_peak_values_for_pair
from waveform2flatfile.ims.response import (
    _get_basic_response_spectrum_for_angle,
    get_sdof_time_series_fast,
)
from waveform2flatfile.processing.prepare import horizontal_components, prepare_im_stream

DB_PATH = Path("../vendenheim/run_trial/vendenheim.sqlite").resolve()
ANGLES = np.radians(np.arange(0.0, 180.0, 1.0))

# %% [markdown]
# ## The approach


# %%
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


def get_rotdpp_sd(
    acceleration_ew: np.ndarray,
    acceleration_ns: np.ndarray,
    time_step: float,
    periods: np.ndarray,
    damping: float = 0.05,
    percentile: float = 50.0,
) -> np.ndarray:
    """RotDpp displacement response spectrum (cm), acceleration in cm/s^2."""
    periods = np.asarray(periods, dtype=float)
    x_ew, _ = get_sdof_time_series_fast(acceleration_ew, periods, damping, time_step)
    x_ns, _ = get_sdof_time_series_fast(acceleration_ns, periods, damping, time_step)
    # [:, :, 2] is the relative displacement; copy to contiguous arrays for numba
    d_ew = np.ascontiguousarray(x_ew[:, :, 2])
    d_ns = np.ascontiguousarray(x_ns[:, :, 2])
    return np.percentile(rotated_peaks(d_ew, d_ns, ANGLES), percentile, axis=0)


def get_rotdpp_peaks(
    acceleration_ew: np.ndarray,
    acceleration_ns: np.ndarray,
    time_step: float,
    percentile: float = 50.0,
) -> np.ndarray:
    """RotDpp [PGA (cm/s^2), PGV (cm/s), PGD (cm)]."""
    v_ew, d_ew = get_velocity_displacement(time_step, acceleration_ew)
    v_ns, d_ns = get_velocity_displacement(time_step, acceleration_ns)
    x_ew = np.column_stack([acceleration_ew, v_ew, d_ew])
    x_ns = np.column_stack([acceleration_ns, v_ns, d_ns])
    return np.percentile(rotated_peaks(x_ew, x_ns, ANGLES), percentile, axis=0)


# %% [markdown]
# ## One record from the trial database
#
# FR.STR (Strasbourg), 4 Dec 2020 Vendenheim earthquake. `prepare_im_stream`
# corrects it to acceleration in cm/s^2 with equal-length components, and
# `horizontal_components` returns the EW and NS arrays by component code.

# %%
engine = create_engine(f"sqlite:///{DB_PATH}")
selection = {
    "event_time": "[2020-12-04T05:58:00, 2020-12-04T06:00:00]",
    "network_code": "=FR",
    "station_code": "=STR",
}
stream, inventory, _ = next(iter(get_segments(engine, selection, group_components=True)))
im_stream = prepare_im_stream(stream, inventory)
acc_ew, acc_ns, time_step = horizontal_components(im_stream)
periods = np.asarray(DEFAULT_SD_PERIODS)
print(im_stream)

# %% [markdown]
# ## Compare with the angle-by-angle approach
#
# Both are run once first, so numba compilation is not timed.

# %%
get_rotdpp_sd(acc_ew[:100], acc_ns[:100], time_step, periods[:2])
get_rotdpp_peaks(acc_ew[:100], acc_ns[:100], time_step)

start = time.perf_counter()
sd_fast = get_rotdpp_sd(acc_ew, acc_ns, time_step, periods)
peaks_fast = get_rotdpp_peaks(acc_ew, acc_ns, time_step)
t_fast = time.perf_counter() - start

start = time.perf_counter()
sd_angles = np.array(
    [
        _get_basic_response_spectrum_for_angle(t, acc_ew, acc_ns, time_step, periods, 0.05)
        for t in ANGLES
    ]
)
sd_slow = np.percentile(sd_angles, 50.0, axis=0)
peaks_angles = np.array([get_peak_values_for_pair(t, acc_ew, acc_ns, time_step) for t in ANGLES])
peaks_slow = np.percentile(peaks_angles, 50.0, axis=0)
t_slow = time.perf_counter() - start

print(f"rotating responses: {t_fast:.2f} s; angle by angle (one process): {t_slow:.2f} s")
print("max relative difference, Sd:", np.max(np.abs(sd_fast / sd_slow - 1.0)))
print("max relative difference, PGA/PGV/PGD:", np.max(np.abs(peaks_fast / peaks_slow - 1.0)))
print("PGA, PGV, PGD RotD50:", peaks_fast)

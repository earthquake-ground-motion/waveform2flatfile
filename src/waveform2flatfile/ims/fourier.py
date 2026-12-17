r"""Fourier amplitude spectra of the two horizontals and their EAS.

Spectra are of ACCELERATION, in cm/s (conversion to displacement is done
downstream of the flatfile). The effective amplitude spectrum combines the
two horizontals:

$$
\mathrm{EAS}(f) = \sqrt{\tfrac{1}{2}\left(|A_{EW}(f)|^2 + |A_{NS}(f)|^2\right)},
$$

optionally smoothed with the Konno-Ohmachi window
(`[intensity_measures] bandwidth`), otherwise interpolated in log-log space at
`[intensity_measures] fas_frequencies`. Frequencies outside the spectrum, or
where the smoothing window holds too few spectral lines, give NaN.
"""

from __future__ import annotations

import numba
import numpy as np
from obspy import Stream

from waveform2flatfile.config.schema import DEFAULT_FAS_FREQUENCIES, IntensityMeasureConfig
from waveform2flatfile.flatfile.columns import spectral_columns
from waveform2flatfile.ims.base import INTENSITY_MEASURES
from waveform2flatfile.processing.prepare import horizontal_components

try:
    # Ideally pykooh should be included in the dependencies ...
    from pykooh import smooth as pykooh_smooth
except ImportError:
    # otherwise we just need the smoothing function - so here it is!
    @numba.jit()
    def pykooh_smooth(ko_freqs, freqs, spectrum, bw, normalize=True, simplified=True):
        # Minimum step
        eps = np.finfo(freqs.dtype).eps

        # Frequency range of significance
        max_ratio = pow(10, 3 / bw)
        min_ratio = 1 / max_ratio

        ko_smooth = np.empty_like(ko_freqs)

        for i, fc in enumerate(ko_freqs):
            if fc < eps:
                # Near zero use 1
                ko_smooth[i] = spectrum[0]
                continue

            total = 0
            window_total = 0
            for j, freq in enumerate(freqs):
                frat = freq / fc
                if simplified and (frat < min_ratio or max_ratio < frat):
                    continue

                if freq < eps:
                    # Skip values outside the range
                    continue
                elif np.abs(freq - fc) < eps:
                    # Avoid division by zero
                    window = 1.0
                else:
                    x = bw * np.log10(frat)
                    window = (np.sin(x) / x) ** 4

                total += window * spectrum[j]
                window_total += window

                if simplified and max_ratio < frat:
                    break
            # Only save the results in the window picked up meaningful amount of
            # values. If this isn't done, then the normalization increases the
            # values with low window_total.
            if window_total > 0.3:
                if normalize:
                    ko_smooth[i] = total / window_total
                else:
                    ko_smooth[i] = total
            else:
                # Fill missing entries with nan
                ko_smooth[i] = np.nan

        return ko_smooth


def nextpow2(nval: int) -> int:
    """The smallest power of two not below `nval`."""
    m_f = np.log2(nval)
    m_i = np.ceil(m_f)
    return int(2.0**m_i)


def get_fourier_spectrum(
    time_series: np.ndarray, time_step: float
) -> tuple[np.ndarray, np.ndarray]:
    """One-sided Fourier amplitude spectrum, zero-padded to a power of two.

    Parameters:

    - `time_series`: the samples.
    - `time_step`: time step (s).

    Returns `(frequencies, amplitudes)` without the zero frequency; the
    amplitudes are `time_step * |FFT|`, in the units of `time_series` × s.
    """
    n_val = nextpow2(len(time_series))
    # numpy.fft.fft will zero-pad records whose length is less than the
    # specified nval
    # Get Fourier spectrum
    fspec = np.fft.fft(time_series, n_val)
    # Get frequency axes
    d_f = 1.0 / (n_val * time_step)
    freq = d_f * np.arange(0.0, (n_val / 2.0), 1.0)
    return freq[1:], time_step * np.absolute(fspec[: int(n_val / 2.0)])[1:]


def get_effective_amplitude_spectrum(
    x_component: np.ndarray, y_component: np.ndarray, time_step: float
) -> tuple[np.ndarray, np.ndarray]:
    """Effective amplitude spectrum of two components, EAS = sqrt((FAS_x² + FAS_y²) / 2).

    Parameters:

    - `x_component`, `y_component`: the two horizontals, same length.
    - `time_step`: time step (s).

    Returns `(eas, frequencies)`, unsmoothed, at the FFT frequencies.
    """
    assert len(x_component) == len(y_component), "Length of two components not the same"
    xfreq, xfas = get_fourier_spectrum(x_component, time_step)
    yfreq, yfas = get_fourier_spectrum(y_component, time_step)
    return np.sqrt(0.5 * (xfas**2.0 + yfas**2.0)), xfreq


def get_horizontal_smoothed_eas(
    stream: Stream,
    frequencies: np.ndarray | None = None,
    bandwidth: float | None = None,
    normalize: bool | None = True,
    simplified: bool | None = False,
) -> np.ndarray:
    """EAS of the two horizontals of a processed record at `frequencies`.

    Parameters:

    - `stream`: processed record (see `waveform2flatfile.processing.prepare`).
    - `frequencies`: output frequencies (Hz); None for
      `waveform2flatfile.config.schema.DEFAULT_FAS_FREQUENCIES`.
    - `bandwidth`: Konno-Ohmachi bandwidth; None to interpolate the
      unsmoothed EAS in log-log space instead.
    - `normalize`, `simplified`: Konno-Ohmachi window options (see `pykooh`).

    Returns the EAS (cm/s) at `frequencies`, NaN where it is undefined.
    """
    if frequencies is None:
        frequencies = np.asarray(DEFAULT_FAS_FREQUENCIES)
    acceleration_x, acceleration_y, time_step = horizontal_components(stream)
    eas, xfreq = get_effective_amplitude_spectrum(acceleration_x, acceleration_y, time_step)
    if bandwidth:
        eas = pykooh_smooth(
            frequencies, xfreq, eas, bw=bandwidth, normalize=normalize, simplified=simplified
        )
    else:
        eas = 10.0 ** np.interp(
            np.log10(frequencies), np.log10(xfreq), np.log10(eas), left=np.nan, right=np.nan
        )
    return eas


class FourierSpectra:
    """Columns `EAS(<f>)` (cm/s) at `[intensity_measures] fas_frequencies`.
    Registered as "fourier"."""

    def columns(self, cfg: IntensityMeasureConfig) -> list[str]:
        """One `EAS(<f>)` column per frequency."""
        freqs = cfg.fas_frequencies.values
        return spectral_columns("EAS", freqs)

    def compute(self, stream: Stream, cfg: IntensityMeasureConfig) -> dict[str, float]:
        """EAS of the processed record."""
        eas = get_horizontal_smoothed_eas(
            stream,
            np.asarray(cfg.fas_frequencies.values),
            bandwidth=cfg.bandwidth,
            normalize=cfg.normalize,
            simplified=cfg.simplified,
        )
        return dict(zip(self.columns(cfg), eas, strict=True))


INTENSITY_MEASURES.register("fourier")(FourierSpectra())

"""SNR spectra, corner frequencies and the bandpass filter.

Ported from `waveform_processing/process_wf.py` (Altindal):
`signal_noise_ratio`, `_get_lc`, `_get_hc`, `determine_bp_freqs`,
`zero_pad`, `bandpass_filter`; the magnitude-dependent low-cut floor is
Bindi's `mag2freq`.
"""

from __future__ import annotations

import math

import numpy as np
from obspy import Stream, Trace

from waveform2flatfile.ims.fourier import get_fourier_spectrum, pykooh_smooth
from waveform2flatfile.processing.steps import padding_samples, remove_padding, zero_pad
from waveform2flatfile.processing.windows import Windows

SNR_FREQUENCIES = np.geomspace(0.01, 100.0, 401)
"""Frequencies (Hz) at which the smoothed SNR is evaluated (those below Nyquist)."""

_FLOOR = 1e-12


def snr_frequencies(nyquist: float) -> np.ndarray:
    """The `SNR_FREQUENCIES` up to `nyquist` (Hz)."""
    return SNR_FREQUENCIES[SNR_FREQUENCIES <= nyquist]


def snr_spectrum(
    trace: Trace, windows: Windows, frequencies: np.ndarray, bandwidth: float = 40.0
) -> np.ndarray:
    """Konno-Ohmachi smoothed signal / noise Fourier amplitude ratio at `frequencies`.

    Parameters:

    - `trace`: one component, acceleration.
    - `windows`: the noise and signal windows.
    - `frequencies`: frequencies (Hz) at which to evaluate the ratio.
    - `bandwidth`: Konno-Ohmachi bandwidth $b$.

    When the noise window is shorter than the signal window (record too
    short before P), the noise amplitudes are scaled by
    sqrt(signal duration / noise duration). Frequencies the smoothing cannot
    resolve (too few spectral lines) give NaN.
    """
    signal = trace.slice(windows.signal_start, windows.signal_end)
    noise = trace.slice(windows.noise_start, windows.noise_end)
    delta = trace.stats.delta
    f_sig, fas_sig = get_fourier_spectrum(signal.data, delta)
    f_noi, fas_noi = get_fourier_spectrum(noise.data, delta)
    if noise.stats.npts < signal.stats.npts:
        fas_noi = fas_noi * math.sqrt(signal.stats.npts / noise.stats.npts)
    smooth_sig = pykooh_smooth(frequencies, f_sig, fas_sig, bandwidth, True, False)
    smooth_noi = pykooh_smooth(frequencies, f_noi, fas_noi, bandwidth, True, False)
    return np.clip(smooth_sig, _FLOOR, None) / np.clip(smooth_noi, _FLOOR, None)


def magnitude_lowcut(magnitude: float) -> float:
    """Low-cut floor (Hz) by magnitude: 0.4 (M <= 4.5), 0.2 (<= 5.5), 0.1 (<= 6.5), 0.05."""
    if magnitude <= 4.5:
        return 0.4
    if magnitude <= 5.5:
        return 0.2
    if magnitude <= 6.5:
        return 0.1
    return 0.05


def _lowcut(snr: np.ndarray, freqs: np.ndarray, threshold: float) -> float:
    """Last frequency below the SNR peak where SNR < threshold (else the first)."""
    below = np.flatnonzero(snr < threshold)
    below = below[below < np.argmax(snr)]
    return float(freqs[below[-1]]) if below.size else float(freqs[0])


def _highcut(snr: np.ndarray, freqs: np.ndarray, threshold: float) -> float:
    """First frequency above the SNR peak where SNR < threshold (else the last)."""
    below = np.flatnonzero(snr < threshold)
    below = below[below > np.argmax(snr)]
    return float(freqs[below[0]]) if below.size else float(freqs[-1])


def corner_frequencies(
    freqs: np.ndarray, snr: np.ndarray, threshold: float, fmin: float, fmax: float
) -> tuple[float, float] | None:
    """(low cut, high cut) in Hz from an SNR curve, or None if there is no usable band.

    The corners bracket the SNR peak where SNR >= `threshold`, bounded to
    [`fmin`, `fmax`]. As in Altindal's `determine_bp_freqs`, if both corners
    are below 1 Hz the search is repeated above 1 Hz. None if the SNR never
    reaches the threshold or the low cut is not below the high cut.
    """
    snr = np.nan_to_num(np.asarray(snr, dtype=float), nan=0.0)
    freqs = np.asarray(freqs, dtype=float)
    if snr.size == 0 or snr.max() < threshold:
        return None
    lc = max(fmin, _lowcut(snr, freqs, threshold))
    hc = min(fmax, _highcut(snr, freqs, threshold))
    if lc < 1.0 and hc < 1.0:
        above = freqs > 1.0
        if not above.any() or snr[above].max() < threshold:
            return None
        lc = max(fmin, _lowcut(snr[above], freqs[above], threshold))
        hc = min(fmax, _highcut(snr[above], freqs[above], threshold))
        if lc < 1.0 and hc < 1.0:
            return None
    if lc >= hc:
        return None
    return lc, hc


def bandpass(
    stream: Stream,
    corners: dict[str, tuple[float, float]],
    order: int = 2,
    acausal: bool = True,
) -> Stream:
    """Butterworth bandpass each trace with its component's corners, in place.

    For acausal filtering, every trace is zero-padded by the same amount,
    set by the lowest low cut, and the padding is removed afterwards, so the
    traces keep their length and start time. Traces whose component is not in
    `corners` are left unchanged.
    """
    n_pad = 0
    if acausal and corners:
        n_pad = padding_samples(
            order, min(lc for lc, _ in corners.values()), stream[0].stats.delta
        )
    for tr in stream:
        band = corners.get(tr.stats.channel[-1])
        if band is None:
            continue
        zero_pad(tr, n_pad)
        tr.filter("bandpass", freqmin=band[0], freqmax=band[1], corners=order, zerophase=acausal)
        remove_padding(tr, n_pad)
    return stream

"""Elementary processing steps on obspy Streams and Traces.

Ported from `waveform_processing/process_wf.py` (Altindal). Components are
selected by orientation code, never by position, and the zero padding added
for acausal filtering is removed again after filtering.
"""

from __future__ import annotations

import math

import numpy as np
from obspy import Stream, Trace
from obspy.core.inventory import Inventory

from waveform2flatfile.processing.quality import RecordRejected


def detrend_taper(stream: Stream, taper_fraction: float = 0.05) -> Stream:
    """Linear detrend, Hann taper at both ends, linear detrend again (in place)."""
    for tr in stream:
        tr.data = tr.data.astype(np.float64)
    stream.detrend("linear")
    stream.taper(max_percentage=taper_fraction, type="hann")
    stream.detrend("linear")
    return stream


def remove_response(stream: Stream, inventory: Inventory, water_level: float = 100.0) -> Stream:
    """Remove the instrument response to acceleration (m/s^2), in place.

    Pre-filter [0.001, 1/120, 0.8 fNyq, fNyq] Hz as in Altindal's `restitute`;
    `water_level` (dB) stabilises the deconvolution.
    Raises `RecordRejected` if the response cannot be removed.
    """
    nyquist = 0.5 * stream[0].stats.sampling_rate
    pre_filt = (0.001, 1.0 / 120.0, 0.8 * nyquist, nyquist)
    try:
        stream.remove_response(
            inventory=inventory, output="ACC", pre_filt=pre_filt, water_level=water_level
        )
    except Exception as exc:  # obspy raises many types for bad metadata
        raise RecordRejected(f"instrument response removal failed: {exc}") from exc
    return stream


def rotate_zne(stream: Stream, inventory: Inventory) -> Stream:
    """Rotate to Z, N, E with the StationXML azimuths and dips, in place."""
    try:
        stream.rotate("->ZNE", inventory=inventory)
    except Exception as exc:
        raise RecordRejected(f"rotation to ZNE failed: {exc}") from exc
    return stream


def padding_samples(order: int, fc_low: float, delta: float) -> int:
    """Zero samples added at EACH end before acausal filtering.

    Total padding 1.5 * order / fc_low s (Converse & Brady 1992), rounded up to
    an even number of seconds and split between both ends.
    """
    pad_duration = 2.0 * math.ceil(1.5 * order / fc_low / 2.0)
    return int(round(pad_duration / delta / 2.0))


def zero_pad(trace: Trace, n_pad: int) -> Trace:
    """`n_pad` zeros at both ends, in place; the start time moves back accordingly."""
    if n_pad > 0:
        pad = np.zeros(n_pad)
        trace.data = np.concatenate((pad, trace.data, pad))
        trace.stats.starttime -= n_pad * trace.stats.delta
    return trace


def remove_padding(trace: Trace, n_pad: int) -> Trace:
    """Undo `zero_pad`, in place."""
    if n_pad > 0:
        trace.data = trace.data[n_pad:-n_pad].copy()
        trace.stats.starttime += n_pad * trace.stats.delta
    return trace

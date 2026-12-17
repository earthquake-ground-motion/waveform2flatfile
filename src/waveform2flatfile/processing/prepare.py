"""Check that a stream is fit for the intensity measures, and a minimal correction.

Every intensity measure takes an obspy `Stream` that satisfies
`validate_im_stream`:

1. it has both horizontal components, N and E (a vertical Z is optional);
2. its traces are acceleration in cm/s^2 (`trace.stats.units == "cm/s^2"`;
   obspy itself does not track units);
3. its traces have the same sampling rate, start time and number of samples.

The flatfile uses the full chain, `processing.chain.process_record`
(response removal, SNR, corner frequencies, filtering). `prepare_im_stream`
here is the minimal correction without filtering (detrend, taper, response
removal, rotation), for quick looks at records and for comparison.
Both end with `finalise_im_stream`.
"""

from __future__ import annotations

import numpy as np
from obspy import Stream
from obspy.core.inventory import Inventory

from waveform2flatfile.processing.quality import (
    HORIZONTALS,
    RecordRejected,
    check_components,
    check_one_trace_per_component,
)
from waveform2flatfile.processing.steps import detrend_taper, remove_response, rotate_zne

__all__ = [
    "ACCELERATION_UNITS",
    "RecordRejected",
    "finalise_im_stream",
    "horizontal_components",
    "prepare_im_stream",
    "validate_im_stream",
]

ACCELERATION_UNITS = "cm/s^2"

_TO_CM_S2 = {"m/s^2": 100.0, "cm/s^2": 1.0}


def prepare_im_stream(
    stream: Stream,
    inventory: Inventory | None,
    *,
    precorrected_units: str = "m/s^2",
    taper_fraction: float = 0.05,
    water_level: float = 100.0,
) -> Stream:
    """Return a corrected, unfiltered copy of `stream` that passes `validate_im_stream`.

    With `inventory`, the instrument response is removed to acceleration and
    the components are rotated to Z/N/E with the StationXML azimuths.
    Without it, the data are taken as pre-corrected acceleration in
    `precorrected_units` ("m/s^2" or "cm/s^2") and must already be N/E.

    Raises `RecordRejected` if a horizontal component is missing (or cannot
    be oriented), if a component has gaps, if the components have different
    sampling rates, or if they do not overlap in time.
    """
    if precorrected_units not in _TO_CM_S2:
        raise ValueError(f"precorrected_units must be one of {sorted(_TO_CM_S2)}")
    st = check_components(stream, inventory)
    detrend_taper(st, taper_fraction)
    if inventory is not None:
        remove_response(st, inventory, water_level)
        rotate_zne(st, inventory)
        st.detrend("linear")
        units = "m/s^2"
    else:
        units = precorrected_units
    return finalise_im_stream(st, units)


def finalise_im_stream(stream: Stream, units: str) -> Stream:
    """Keep Z/N/E, convert from `units` to cm/s^2, equalise lengths and validate."""
    if units not in _TO_CM_S2:
        raise ValueError(f"units must be one of {sorted(_TO_CM_S2)}")
    keep = Stream([tr for tr in stream if tr.stats.channel[-1] in ("Z", *HORIZONTALS)])
    for tr in keep:
        tr.data = tr.data * _TO_CM_S2[units]
        tr.stats.units = ACCELERATION_UNITS
    _equalise_length(keep)
    validate_im_stream(keep)
    return keep


def validate_im_stream(stream: Stream) -> None:
    """Raise `RecordRejected` unless `stream` is fit for the intensity measures."""
    check_one_trace_per_component(stream)
    orientations = {tr.stats.channel[-1] for tr in stream}
    missing = [c for c in HORIZONTALS if c not in orientations]
    if missing:
        raise RecordRejected(f"missing horizontal component(s): {', '.join(missing)}")
    wrong_units = [tr.id for tr in stream if tr.stats.get("units") != ACCELERATION_UNITS]
    if wrong_units:
        raise RecordRejected(f"not acceleration in {ACCELERATION_UNITS}: {', '.join(wrong_units)}")
    if len({tr.stats.sampling_rate for tr in stream}) != 1:
        raise RecordRejected("components have different sampling rates")
    if len({tr.stats.npts for tr in stream}) != 1:
        raise RecordRejected("components have different lengths")
    if len({tr.stats.starttime.ns for tr in stream}) != 1:
        raise RecordRejected("components start at different times")


def horizontal_components(stream: Stream) -> tuple[np.ndarray, np.ndarray, float]:
    """(acceleration EW, acceleration NS, time step) of a validated stream."""
    validate_im_stream(stream)
    ew = stream.select(component="E")[0]
    ns = stream.select(component="N")[0]
    return ew.data, ns.data, ew.stats.delta


def _equalise_length(stream: Stream) -> None:
    """Trim to the common time span and the same number of samples."""
    start = max(tr.stats.starttime for tr in stream)
    end = min(tr.stats.endtime for tr in stream)
    if end <= start:
        raise RecordRejected("components do not overlap in time")
    stream.trim(start, end, nearest_sample=False)
    npts = min(tr.stats.npts for tr in stream)
    if npts < 2:
        raise RecordRejected("components overlap by less than two samples")
    for tr in stream:
        tr.data = tr.data[:npts]
        # same sampling rate and start within one sample: align start times
        tr.stats.starttime = start

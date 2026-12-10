"""Prepare a record for the intensity measures, and check it is fit for them.

Every intensity measure takes an obspy `Stream` that satisfies
`validate_im_stream`:

1. it has both horizontal components, N and E (a vertical Z is optional);
2. its traces are acceleration in cm/s^2 (`trace.stats.units == "cm/s^2"`,
   set by `prepare_im_stream`; obspy itself does not track units);
3. its traces have the same sampling rate, start time and number of samples.

`prepare_im_stream` turns a raw stream2segment record into such a stream, or
raises `RecordRejected` with the reason. `flatfile.row.make_row` turns that
into a stream2segment `SkipSegment`, so the record gets no flatfile row and
the reason goes to `process.log`.

The correction here is the minimal one (demean, taper, response removal).
The full chain (SNR, corner frequencies, filtering) is phase 3 and will slot
in before the final checks.
"""

from __future__ import annotations

import numpy as np
from obspy import Stream
from obspy.core.inventory import Inventory

ACCELERATION_UNITS = "cm/s^2"
HORIZONTALS = ("N", "E")

_TO_CM_S2 = {"m/s^2": 100.0, "cm/s^2": 1.0}


class RecordRejected(Exception):
    """The record cannot be used for the intensity measures."""


def prepare_im_stream(
    stream: Stream,
    inventory: Inventory | None,
    *,
    precorrected_units: str = "m/s^2",
    taper_fraction: float = 0.05,
) -> Stream:
    """Return a copy of `stream` that passes `validate_im_stream`.

    With `inventory`, the instrument response is removed to acceleration and
    "1"/"2" components are rotated to N/E with the StationXML azimuths.
    Without it, the data are taken as pre-corrected acceleration in
    `precorrected_units` ("m/s^2" or "cm/s^2") and must already be N/E.

    Raises `RecordRejected` if a horizontal component is missing (or cannot
    be oriented), if a component has gaps, if the components have different
    sampling rates, or if they do not overlap in time.
    """
    if precorrected_units not in _TO_CM_S2:
        raise ValueError(f"precorrected_units must be one of {sorted(_TO_CM_S2)}")
    st = stream.copy()
    st.merge(method=1)
    if any(np.ma.is_masked(tr.data) for tr in st):
        raise RecordRejected("gaps in the record")
    _check_one_trace_per_component(st)

    orientations = {tr.stats.channel[-1] for tr in st}
    can_rotate = inventory is not None and {"1", "2"} <= orientations
    if not set(HORIZONTALS) <= orientations and not can_rotate:
        raise RecordRejected(
            f"needs both horizontal components (N and E), has {''.join(sorted(orientations))}"
        )

    rates = {tr.stats.sampling_rate for tr in st}
    if len(rates) != 1:
        raise RecordRejected(f"components have different sampling rates: {sorted(rates)}")

    for tr in st:
        tr.data = tr.data.astype(np.float64)
    st.detrend("demean")
    st.taper(max_percentage=taper_fraction, type="cosine")

    if inventory is not None:
        nyquist = 0.5 * rates.pop()
        pre_filt = (0.02, 0.05, 0.8 * nyquist, 0.9 * nyquist)
        try:
            st.remove_response(inventory=inventory, output="ACC", pre_filt=pre_filt)
            st.rotate("->ZNE", inventory=inventory)
        except Exception as exc:  # obspy raises many types for bad metadata
            raise RecordRejected(f"instrument correction failed: {exc}") from exc
        scale = _TO_CM_S2["m/s^2"]
    else:
        scale = _TO_CM_S2[precorrected_units]

    keep = Stream([tr for tr in st if tr.stats.channel[-1] in ("Z", *HORIZONTALS)])
    for tr in keep:
        tr.data = tr.data * scale
        tr.stats.units = ACCELERATION_UNITS

    _equalise_length(keep)
    validate_im_stream(keep)
    return keep


def validate_im_stream(stream: Stream) -> None:
    """Raise `RecordRejected` unless `stream` is fit for the intensity measures."""
    _check_one_trace_per_component(stream)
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


def _check_one_trace_per_component(stream: Stream) -> None:
    codes = [tr.stats.channel[-1] for tr in stream]
    dupes = sorted({c for c in codes if codes.count(c) > 1})
    if dupes:
        raise RecordRejected(f"more than one trace for component(s) {', '.join(dupes)}")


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

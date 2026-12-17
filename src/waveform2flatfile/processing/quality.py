"""Record checks that reject a record: missing components, gaps, saturation.

`RecordRejected` is raised by every step of the processing chain when a
record cannot be used; `flatfile.row.make_row` turns it into a
stream2segment `SkipSegment`, so the reason goes to `process.log`.
"""

from __future__ import annotations

import numpy as np
from obspy import Stream
from obspy.core.inventory import Inventory

HORIZONTALS = ("N", "E")
"""Orientation codes of the two horizontal components."""


class RecordRejected(Exception):
    """The record cannot be used for the intensity measures."""


def check_components(stream: Stream, inventory: Inventory | None) -> Stream:
    """Return a merged float64 copy of `stream` with one gap-free trace per component.

    Raises `RecordRejected` if a component has gaps or more than one trace,
    if a horizontal component is missing (N and E, or 1 and 2 when
    `inventory` can orient them), or if the sampling rates differ.
    """
    st = stream.copy()
    st.merge(method=1)
    if any(np.ma.is_masked(tr.data) for tr in st):
        raise RecordRejected("gaps in the record")
    check_one_trace_per_component(st)

    orientations = {tr.stats.channel[-1] for tr in st}
    can_rotate = inventory is not None and {"1", "2"} <= orientations
    if not set(HORIZONTALS) <= orientations and not can_rotate:
        raise RecordRejected(
            f"needs both horizontal components (N and E), has {''.join(sorted(orientations))}"
        )
    rates = {tr.stats.sampling_rate for tr in st}
    if len(rates) != 1:
        raise RecordRejected(f"components have different sampling rates: {sorted(rates)}")
    return st


def check_one_trace_per_component(stream: Stream) -> None:
    """Raise `RecordRejected` if a component code appears on more than one trace."""
    codes = [tr.stats.channel[-1] for tr in stream]
    dupes = sorted({c for c in codes if codes.count(c) > 1})
    if dupes:
        raise RecordRejected(f"more than one trace for component(s) {', '.join(dupes)}")


def check_saturation(stream: Stream, bits: int = 24, fraction: float = 0.8) -> None:
    """Raise `RecordRejected` if any trace (raw counts) reaches `fraction` of full scale.

    Full scale is 2^(bits - 1) counts. StationXML has no standard field for
    the digitiser bit depth, so `bits` comes from the configuration.
    """
    level = fraction * 2.0 ** (bits - 1)
    for tr in stream:
        peak = float(np.nanmax(np.abs(tr.data))) if tr.stats.npts else 0.0
        if peak >= level:
            raise RecordRejected(
                f"saturated: {tr.id} peaks at {peak:.0f} counts "
                f"(>= {100 * fraction:g} % of 2^{bits - 1})"
            )

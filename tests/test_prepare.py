import numpy as np
import pytest
from obspy import Stream, Trace, UTCDateTime

from waveform2flatfile.processing.prepare import (
    ACCELERATION_UNITS,
    RecordRejected,
    horizontal_components,
    prepare_im_stream,
    validate_im_stream,
)

T0 = UTCDateTime(2020, 1, 1)


def _trace(cha, npts=1000, start=T0, rate=100.0, value=1.0):
    data = np.sin(np.arange(npts) / 10.0) * value
    return Trace(
        data=data,
        header=dict(
            network="FR",
            station="STR",
            location="00",
            channel=cha,
            sampling_rate=rate,
            starttime=start,
        ),
    )


def test_precorrected_record_becomes_equal_length_cm_s2():
    st = Stream(
        [
            _trace("HNZ", npts=1000),
            _trace("HNN", npts=1200, start=T0 - 1),
            _trace("HNE", npts=900, start=T0 + 0.5),
        ]
    )
    out = prepare_im_stream(st, None)
    validate_im_stream(out)
    assert {tr.stats.npts for tr in out} == {900}
    assert all(tr.stats.starttime == T0 + 0.5 for tr in out)
    assert all(tr.stats.units == ACCELERATION_UNITS for tr in out)
    ew, ns, dt = horizontal_components(out)
    assert dt == 0.01 and len(ew) == len(ns) == 900
    # m/s^2 -> cm/s^2 (demean + 5 % taper leave the middle peak near 100)
    assert np.abs(ew).max() == pytest.approx(100, rel=0.05)
    assert st[0].stats.get("units") is None  # input untouched


def test_cm_s2_input_is_not_rescaled():
    st = Stream([_trace("HNN"), _trace("HNE")])
    out = prepare_im_stream(st, None, precorrected_units="cm/s^2")
    assert np.abs(out[0].data).max() == pytest.approx(1, rel=0.05)


@pytest.mark.parametrize(
    ("channels", "message"),
    [
        (["HNZ", "HNN"], "both horizontal"),
        (["HNZ"], "both horizontal"),
        (["HNZ", "HN1", "HN2"], "both horizontal"),  # cannot orient without StationXML
    ],
)
def test_missing_horizontal_rejected(channels, message):
    with pytest.raises(RecordRejected, match=message):
        prepare_im_stream(Stream([_trace(c) for c in channels]), None)


def test_gaps_rejected():
    st = Stream([_trace("HNN"), _trace("HNE", npts=400), _trace("HNE", npts=400, start=T0 + 6)])
    with pytest.raises(RecordRejected, match="gaps"):
        prepare_im_stream(st, None)


def test_different_sampling_rates_rejected():
    st = Stream([_trace("HNN"), _trace("HNE", rate=200.0, npts=2000)])
    with pytest.raises(RecordRejected, match="sampling"):
        prepare_im_stream(st, None)


def test_no_overlap_rejected():
    st = Stream([_trace("HNN"), _trace("HNE", start=T0 + 100)])
    with pytest.raises(RecordRejected, match="overlap"):
        prepare_im_stream(st, None)


def test_validate_rejects_unprepared_stream():
    st = Stream([_trace("HNN"), _trace("HNE")])
    with pytest.raises(RecordRejected, match="cm/s"):
        validate_im_stream(st)
    for tr in st:
        tr.stats.units = ACCELERATION_UNITS
    st[1].data = st[1].data[:-1]
    with pytest.raises(RecordRejected, match="lengths"):
        validate_im_stream(st)

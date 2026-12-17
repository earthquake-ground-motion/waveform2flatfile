"""Unit tests of the processing chain on synthetic records (no network)."""

import math

import numpy as np
import pytest
from obspy import Stream, Trace, UTCDateTime

from waveform2flatfile.config.schema import (
    ConfigError,
    DistanceWindowConfig,
    EnergyWindowConfig,
    ProcessingConfig,
)
from waveform2flatfile.processing.chain import corner_bounds, process_record
from waveform2flatfile.processing.filtering import (
    bandpass,
    corner_frequencies,
    magnitude_lowcut,
)
from waveform2flatfile.processing.quality import RecordRejected, check_saturation
from waveform2flatfile.processing.steps import padding_samples, remove_padding, zero_pad
from waveform2flatfile.processing.windows import (
    Windows,
    clip_to_record,
    distance_windows,
    energy_windows,
    window_duration,
)

from .s2s_db import NOISE_S, SAMPLING_RATE, synthetic_record

P = UTCDateTime(2020, 1, 1, 12)
START = P - NOISE_S


def _trace(cha, data, start=START):
    return Trace(
        data=np.asarray(data, dtype=float),
        header=dict(
            network="XX",
            station="SYN",
            location="",
            channel=cha,
            sampling_rate=SAMPLING_RATE,
            starttime=start,
        ),
    )


def _record(seed=1, quiet_z=False):
    st = Stream()
    for i, comp in enumerate("ZNE"):
        data = synthetic_record(seed + i)
        if comp == "Z" and quiet_z:
            data = 10.0 * np.random.default_rng(seed).normal(size=data.size)
        st.append(_trace("HN" + comp, data))
    return st


# --- quality -----------------------------------------------------------------


@pytest.mark.parametrize("bits", [16, 24])
def test_saturation_threshold(bits):
    level = 0.8 * 2 ** (bits - 1)
    check_saturation(Stream([_trace("HNE", [0, level - 1, -(level - 1)])]), bits, 0.8)
    with pytest.raises(RecordRejected, match="saturated"):
        check_saturation(Stream([_trace("HNE", [0, -level])]), bits, 0.8)


# --- steps --------------------------------------------------------------------


def test_padding_is_removed_exactly():
    tr = _trace("HNE", np.arange(1000.0))
    n_pad = padding_samples(order=2, fc_low=0.1, delta=tr.stats.delta)
    assert n_pad == 1500  # 1.5 * 2 / 0.1 = 30 s, split over both ends
    zero_pad(tr, n_pad)
    assert tr.stats.npts == 1000 + 2 * n_pad
    assert tr.stats.starttime == START - 15
    remove_padding(tr, n_pad)
    assert tr.stats.npts == 1000
    assert tr.stats.starttime == START
    np.testing.assert_array_equal(tr.data, np.arange(1000.0))


def test_bandpass_keeps_length_and_start():
    st = _record()
    bandpass(st, {"N": (0.5, 20.0), "E": (0.4, 25.0)}, order=2, acausal=True)
    assert {tr.stats.npts for tr in st} == {int((NOISE_S + 120) * SAMPLING_RATE)}
    assert {tr.stats.starttime.ns for tr in st} == {START.ns}


# --- windows ------------------------------------------------------------------


@pytest.mark.parametrize("rhypo, duration", [(1.0, 30.0), (60.0, 40.0), (1000.0, 115.0)])
def test_distance_window_duration(rhypo, duration):
    assert window_duration(rhypo, DistanceWindowConfig()) == duration


def test_distance_windows_around_p():
    w = distance_windows(Stream(), P, 60.0, DistanceWindowConfig())
    assert (w.noise_start, w.noise_end) == (P - 45, P - 5)
    assert (w.signal_start, w.signal_end) == (P - 5, P + 35)


def test_distance_windows_need_distance():
    with pytest.raises(RecordRejected, match="distance"):
        distance_windows(Stream(), P, math.nan, DistanceWindowConfig())


def test_energy_window_brackets_burst():
    n = int(NOISE_S * SAMPLING_RATE) + 12000
    data = np.zeros(n)
    i0 = int((NOISE_S + 10) * SAMPLING_RATE)  # boxcar from P + 10 s to P + 20 s
    data[i0 : i0 + 1000] = 1.0
    st = Stream([_trace("HNN", data), _trace("HNE", data)])
    w = energy_windows(st, P, 0.0, EnergyWindowConfig())
    assert abs(w.signal_start - (P + 11)) <= 0.02
    assert abs(w.signal_end - (P + 19)) <= 0.02
    assert w.noise_end == P - 2
    assert w.noise_duration == pytest.approx(w.signal_duration)


def test_clip_to_record():
    w = Windows(P - 120, P - 5, P - 5, P + 110)
    c = clip_to_record(w, START, P + 100)
    assert (c.noise_start, c.signal_end) == (START, P + 100)
    with pytest.raises(RecordRejected, match="noise"):
        clip_to_record(w, P - 7, P + 100)


# --- corner frequencies -------------------------------------------------------


FREQS = np.geomspace(0.01, 50, 200)


def test_corners_from_snr_curve():
    snr = np.where((FREQS > 0.5) & (FREQS < 20), 10.0, 1.0)
    lc, hc = corner_frequencies(FREQS, snr, 3.0, 0.05, 30.0)
    assert lc == pytest.approx(0.5, rel=0.05)
    assert hc == pytest.approx(20.0, rel=0.05)


def test_corners_bounded():
    snr = np.full_like(FREQS, 10.0)
    assert corner_frequencies(FREQS, snr, 3.0, 0.4, 30.0) == (0.4, 30.0)


def test_corners_none_when_snr_low():
    assert corner_frequencies(FREQS, np.full_like(FREQS, 2.0), 3.0, 0.05, 30.0) is None


def test_corners_research_above_1hz():
    snr = np.where(FREQS < 0.5, 10.0, 1.0) + np.where((FREQS > 2) & (FREQS < 8), 5.0, 0.0)
    lc, hc = corner_frequencies(FREQS, snr, 3.0, 0.01, 30.0)
    assert lc == pytest.approx(2.0, rel=0.05)
    assert hc == pytest.approx(8.0, rel=0.05)


@pytest.mark.parametrize("mag, fc", [(3.0, 0.4), (4.5, 0.4), (5.0, 0.2), (6.0, 0.1), (7.0, 0.05)])
def test_magnitude_lowcut(mag, fc):
    assert magnitude_lowcut(mag) == fc


def test_corner_bounds():
    cfg = ProcessingConfig()
    assert corner_bounds(3.0, 50.0, cfg) == (0.4, 30.0)
    assert corner_bounds(7.0, 20.0, cfg) == (0.05, 18.0)
    assert corner_bounds(3.0, 50.0, ProcessingConfig(magnitude_lowcut=False)) == (0.05, 30.0)


# --- whole chain --------------------------------------------------------------


@pytest.mark.parametrize("method", ["distance", "energy"])
def test_process_record(method):
    cfg = ProcessingConfig(snr_window=method)
    rec = process_record(_record(), None, P, 20.0, 3.5, cfg)
    assert sorted(tr.stats.channel[-1] for tr in rec.stream) == ["E", "N", "Z"]
    assert rec.vertical_snr_ok is True
    assert rec.window_method == method
    for lc, hc in rec.corners.values():
        assert 0.4 <= lc < hc <= 30.0
    assert {tr.stats.units for tr in rec.stream} == {"cm/s^2"}


def test_noisy_vertical_is_dropped_and_flagged():
    rec = process_record(_record(quiet_z=True), None, P, 20.0, 3.5, ProcessingConfig())
    assert rec.vertical_snr_ok is False
    assert "Z" not in rec.corners
    assert sorted(tr.stats.channel[-1] for tr in rec.stream) == ["E", "N"]


def test_noisy_horizontal_rejects_record():
    st = _record()
    st.select(component="N")[0].data = 10.0 * np.random.default_rng(0).normal(
        size=st[0].stats.npts
    )
    with pytest.raises(RecordRejected, match="usable band.*N"):
        process_record(st, None, P, 20.0, 3.5, ProcessingConfig())


# --- configuration ------------------------------------------------------------


def test_processing_config_from_dict():
    cfg = ProcessingConfig.from_dict(
        {
            "snr_window": "energy",
            "energy_window": {"energy_range": [0.05, 0.95]},
            "distance_window": {"max_duration": 100},
        }
    )
    assert cfg.energy_window.energy_range == (0.05, 0.95)
    assert cfg.distance_window.max_duration == 100


@pytest.mark.parametrize(
    "values, match",
    [
        ({"snr_window": "manual"}, "snr_window"),
        ({"saturation_fraction": 1.5}, "saturation_fraction"),
        ({"energy_window": {"energy_range": [0.9, 0.1]}}, "energy_range"),
        ({"distance_window": {"unknown": 1}}, "distance_window"),
    ],
)
def test_processing_config_rejects(values, match):
    with pytest.raises(ConfigError, match=match):
        ProcessingConfig.from_dict(values)

"""The record processing chain used for the flatfile: `process_record`.

For one 3-component record (raw counts with an inventory, or pre-corrected
acceleration without one):

1. merge, reject gaps, check the components (`quality.check_components`);
2. skip saturated records (raw counts only, `quality.check_saturation`);
3. linear detrend and Hann taper;
4. remove the instrument response to acceleration and rotate to Z/N/E;
5. noise and signal windows, by distance or by energy (`windows`);
6. Konno-Ohmachi smoothed SNR spectrum per component (`filtering.snr_spectrum`);
7. corner frequencies per component, bounded below by the magnitude-dependent
   low cut and above by min(highcut_max, fraction x Nyquist);
8. skip the record if a horizontal has no usable band; drop Z (and flag it)
   if only the vertical has none;
9. taper, zero-pad, Butterworth bandpass per component, remove the padding;
10. convert to cm/s^2 and equalise lengths (`prepare.finalise_im_stream`).

Every rejection raises `RecordRejected` with the reason.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from obspy import Stream, UTCDateTime
from obspy.core.inventory import Inventory

from waveform2flatfile.config.schema import ProcessingConfig
from waveform2flatfile.processing.filtering import (
    bandpass,
    corner_frequencies,
    magnitude_lowcut,
    snr_frequencies,
    snr_spectrum,
)
from waveform2flatfile.processing.prepare import finalise_im_stream
from waveform2flatfile.processing.quality import (
    HORIZONTALS,
    RecordRejected,
    check_components,
    check_saturation,
)
from waveform2flatfile.processing.steps import detrend_taper, remove_response, rotate_zne
from waveform2flatfile.processing.windows import Windows, snr_windows


@dataclass(slots=True)
class ProcessedRecord:
    """Output of `process_record`."""

    stream: Stream
    """N, E (and Z if it passed the SNR test) acceleration in cm/s^2, filtered."""
    corners: dict[str, tuple[float, float]] = field(default_factory=dict)
    """Component code ("N", "E", "Z") -> (low cut, high cut) in Hz."""
    vertical_snr_ok: bool | None = None
    """False if Z failed the SNR test (and was dropped); None if there is no Z."""
    windows: Windows | None = None
    window_method: str = ""

    @property
    def usable_band(self) -> tuple[float, float]:
        """(max horizontal low cut, min horizontal high cut) in Hz."""
        horiz = [self.corners[c] for c in HORIZONTALS]
        return max(lc for lc, _ in horiz), min(hc for _, hc in horiz)


def corner_bounds(
    magnitude: float | None, nyquist: float, cfg: ProcessingConfig
) -> tuple[float, float]:
    """(lowest low cut, highest high cut) allowed for this record, Hz."""
    fmin = cfg.lowcut_min
    if cfg.magnitude_lowcut and magnitude is not None and math.isfinite(magnitude):
        fmin = max(fmin, magnitude_lowcut(magnitude))
    fmax = min(cfg.highcut_max, cfg.highcut_nyquist_fraction * nyquist)
    return fmin, fmax


def process_record(
    stream: Stream,
    inventory: Inventory | None,
    p_time: UTCDateTime,
    rhypo: float,
    magnitude: float | None,
    cfg: ProcessingConfig,
    *,
    precorrected_units: str = "m/s^2",
) -> ProcessedRecord:
    """Process one record for the intensity measures; see the module docstring.

    `p_time` is the (theoretical) P arrival, `rhypo` the hypocentral distance
    in km (used by the distance-based windows), `magnitude` sets the low-cut
    floor when `cfg.magnitude_lowcut` is true. Without `inventory` the data
    are taken as pre-corrected acceleration in `precorrected_units`, already
    oriented N/E, and no saturation check is possible.
    """
    st = check_components(stream, inventory)
    if inventory is not None:
        check_saturation(st, cfg.saturation_bits, cfg.saturation_fraction)
    detrend_taper(st, cfg.taper_fraction)
    if inventory is not None:
        remove_response(st, inventory, cfg.water_level)
        rotate_zne(st, inventory)
        st.detrend("linear")
        units = "m/s^2"
    else:
        units = precorrected_units
    st = Stream([tr for tr in st if tr.stats.channel[-1] in ("Z", *HORIZONTALS)])
    if not {tr.stats.channel[-1] for tr in st} >= set(HORIZONTALS):
        raise RecordRejected("no N and E components after rotation")

    windows = snr_windows(st, UTCDateTime(p_time), rhypo, cfg)
    nyquist = 0.5 * st[0].stats.sampling_rate
    freqs = snr_frequencies(nyquist)
    fmin, fmax = corner_bounds(magnitude, nyquist, cfg)

    corners: dict[str, tuple[float, float]] = {}
    failed: list[str] = []
    for tr in st:
        comp = tr.stats.channel[-1]
        snr = snr_spectrum(tr, windows, freqs, cfg.snr_bandwidth)
        band = corner_frequencies(freqs, snr, cfg.snr_threshold, fmin, fmax)
        if band is None:
            failed.append(comp)
        else:
            corners[comp] = band
    bad_horizontals = [c for c in HORIZONTALS if c in failed]
    if bad_horizontals:
        raise RecordRejected(
            f"no usable band (SNR < {cfg.snr_threshold:g} within "
            f"{fmin:g}-{fmax:g} Hz) on component(s) {', '.join(bad_horizontals)}"
        )
    has_z = any(tr.stats.channel[-1] == "Z" for tr in st)
    vertical_ok = None if not has_z else "Z" not in failed
    if vertical_ok is False:
        st = Stream([tr for tr in st if tr.stats.channel[-1] != "Z"])

    st.taper(max_percentage=cfg.taper_fraction, type="hann")
    bandpass(st, corners, cfg.filter_corners, cfg.acausal)
    return ProcessedRecord(
        stream=finalise_im_stream(st, units),
        corners=corners,
        vertical_snr_ok=vertical_ok,
        windows=windows,
        window_method=cfg.snr_window,
    )

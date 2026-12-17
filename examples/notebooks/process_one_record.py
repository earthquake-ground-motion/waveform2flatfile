# %% [markdown]
# # Process one record and compare it with the unprocessed record
#
# This notebook runs the waveform2flatfile processing chain on a single
# record from the stream2segment database, computes its intensity measures,
# and compares the processed record with the unprocessed one.
#
# The steps:
#
# 1. read the run configuration (TOML) and pick a record by its `wfid`;
# 2. load the raw record (all components of one instrument) from the database;
# 3. run `process_record`, the chain `wv2ff run` uses for the flatfile;
# 4. compute the intensity measures of the processed record and, for
#    comparison, of the unprocessed record (response removed, not filtered);
# 5. plot raw counts, unprocessed and processed acceleration and
#    displacement, their Fourier
#    spectra with the signal-to-noise ratio and corner frequencies, and the
#    response and effective amplitude spectra.
#
# "Unprocessed" means corrected to acceleration in cm/s² (detrend, taper,
# instrument response, rotation to Z/N/E) but not filtered: `prepare_im_stream`.
#
# Run it from the repository root with the `explore` group installed:
#
# ```console
# uv run --group explore jupyter lab examples/notebooks/process_one_record.ipynb
# ```
#
# or as a plain script: `uv run --group explore python examples/notebooks/process_one_record.py`.

# %%
import os
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from obspy import Stream, UTCDateTime
from sqlalchemy import create_engine
from stream2segment.process import get_segments

from waveform2flatfile.config import load_config
from waveform2flatfile.flatfile.row import IM_NAMES, make_wfid
from waveform2flatfile.ims import INTENSITY_MEASURES
from waveform2flatfile.ims.fourier import get_fourier_spectrum
from waveform2flatfile.metadata.distances import (
    epicentral_distance_km,
    hypocentral_distance_km,
)
from waveform2flatfile.processing.chain import process_record
from waveform2flatfile.processing.filtering import snr_frequencies, snr_spectrum
from waveform2flatfile.processing.prepare import prepare_im_stream
from waveform2flatfile.processing.quality import RecordRejected

# The configuration of the run whose database you want to read. Its
# [processing] and [intensity_measures] settings are the ones applied here.
# Relative paths are resolved against this notebook's folder; the
# WV2FF_CONFIG environment variable overrides the default.
HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
CONFIG_PATH = Path(
    os.environ.get("WV2FF_CONFIG", HERE / "../vendenheim/config_trial.toml")
).resolve()

# The record to process: a flatfile `wfid`, or None to take the closest
# record of the largest event in the database.
WFID: str | None = None

config = load_config(CONFIG_PATH)
DB_URL = config.run.db
DB_PATH = Path(DB_URL.removeprefix("sqlite:///"))
print(CONFIG_PATH, "\n", DB_URL, DB_PATH.is_file())

# `get_segments` needs an Engine (not the URL string) in stream2segment dev2.
engine = create_engine(DB_URL)

# %% [markdown]
# ## 1. Choose a record
#
# `wfid` is `<event_id>_<network>.<station>.<location>.<instrument>`, as in
# the flatfile.


# %%
def record_wfid(stream: Stream, event_ids: dict[int, str]) -> str:
    meta = stream[0].stats.segment_metadata
    event_id = event_ids.get(meta.event_id, str(meta.event_id))
    return make_wfid(
        event_id, meta.network_code, meta.station_code, meta.location_code, meta.channel_code[:2]
    )


with sqlite3.connect(DB_PATH) as conn:
    event_ids = dict(conn.execute("SELECT id, eventid FROM event").fetchall())
    largest_event = conn.execute(
        "SELECT id FROM event ORDER BY magnitude DESC LIMIT 1"
    ).fetchone()[0]


def load_record(wfid: str | None):
    """(stream, inventory, event) of one record; the closest record of the
    largest event if `wfid` is None."""
    if wfid is None:
        records = list(
            get_segments(engine, {"event_id": f"={largest_event}"}, group_components=True)
        )
        records = [r for r in records if r[1] is not None and len(r[0]) >= 3]
        return min(records, key=lambda r: r[0][0].stats.segment_metadata.event_distance_km)
    event_id, nslc = wfid.rsplit("_", 1)  # event ids may contain "_" themselves
    net, sta, loc, instrument = nslc.split(".")
    db_event = [k for k, v in event_ids.items() if v == event_id]
    if not db_event:
        raise KeyError(f"event {event_id} not in {DB_PATH}")
    selection = {
        "event_id": f"={db_event[0]}",
        "network_code": f"={net}",
        "station_code": f"={sta}",
    }
    for stream, inventory, event in get_segments(engine, selection, group_components=True):
        meta = stream[0].stats.segment_metadata
        if meta.location_code == loc and meta.channel_code[:2] == instrument:
            return stream, inventory, event
    raise KeyError(f"no record {wfid}")


raw, inventory, event = load_record(WFID)
wfid = record_wfid(raw, event_ids)
print(wfid)
print(raw)

# %% [markdown]
# ## 2. Record metadata
#
# The chain needs the P arrival (for the noise and signal windows), the
# hypocentral distance (distance-based windows) and the magnitude (low-cut
# floor). They are computed exactly as in `flatfile.row.make_row`.
# `arrival_time` is a naive datetime in UTC: wrap it in `UTCDateTime`
# (`datetime.timestamp()` would read it as local time).

# %%
meta = raw[0].stats.segment_metadata
p_time = UTCDateTime(meta.arrival_time)
repi = epicentral_distance_km(
    meta.event_latitude, meta.event_longitude, meta.latitude, meta.longitude
)
rhypo = hypocentral_distance_km(repi, meta.event_depth_km)
print(
    f"M{meta.event_magnitude} {meta.event_magnitude_type}, Repi {repi:.1f} km, "
    f"Rhypo {rhypo:.1f} km, P at {p_time}"
)

# %% [markdown]
# ## 3. Process the record
#
# `process_record` returns a `ProcessedRecord`: the processed stream
# (filtered acceleration in cm/s²), the corner frequencies per component,
# the vertical SNR flag and the noise and signal windows. A record the
# flatfile would skip raises `RecordRejected` with the reason.

# %%
try:
    record = process_record(raw, inventory, p_time, rhypo, meta.event_magnitude, config.processing)
except RecordRejected as exc:
    raise SystemExit(f"{wfid} is rejected by the processing chain: {exc}") from exc

print(record.stream)
print("window method:", record.window_method)
print("noise window: ", record.windows.noise_start, "to", record.windows.noise_end)
print("signal window:", record.windows.signal_start, "to", record.windows.signal_end)
for comp, (lc, hc) in sorted(record.corners.items()):
    print(f"{comp}: low cut {lc:.3g} Hz, high cut {hc:.3g} Hz")
print("vertical SNR ok:", record.vertical_snr_ok)
print("usable band: {:.3g} to {:.3g} Hz".format(*record.usable_band))

# %% [markdown]
# ## 4. Intensity measures, processed and unprocessed
#
# The IM classes registered in `waveform2flatfile.ims` are the ones the
# flatfile uses (`IM_NAMES`); each takes a stream and the
# `[intensity_measures]` settings and returns flatfile columns.

# %%
unprocessed = prepare_im_stream(raw, inventory)


def intensity_measures(stream: Stream) -> pd.Series:
    values: dict[str, float] = {}
    for name in IM_NAMES:
        values |= INTENSITY_MEASURES.get(name).compute(stream, config.intensity_measures)
    return pd.Series(values)


ims = pd.DataFrame(
    {
        "processed": intensity_measures(record.stream),
        "unprocessed": intensity_measures(unprocessed),
    }
)
ims["ratio"] = ims["processed"] / ims["unprocessed"]
ims.loc[["PGA", "PGV"]]

# %%
sd_cols = [c for c in ims.index if c.startswith("Sd(")]
eas_cols = [c for c in ims.index if c.startswith("EAS(")]
periods = np.array([float(c[3:-1]) for c in sd_cols])
freqs = np.array([float(c[4:-1]) for c in eas_cols])
ims.loc[sd_cols].iloc[:: max(1, len(sd_cols) // 12)]

# %% [markdown]
# ## 5. Raw record (counts)

# %%
fig, axes = plt.subplots(len(raw), 1, sharex=True, figsize=(10, 1.8 * len(raw)))
for ax, tr in zip(np.atleast_1d(axes), sorted(raw, key=lambda t: t.stats.channel), strict=True):
    t = tr.times(reftime=p_time)
    ax.plot(t, tr.data, lw=0.5, color="0.3")
    ax.axvline(0, color="r", ls="--", lw=0.8)
    ax.set_ylabel(f"{tr.stats.channel}\n(counts)")
np.atleast_1d(axes)[0].set_title(f"{wfid}: raw record")
np.atleast_1d(axes)[-1].set_xlabel("Time after P (s)")
fig.tight_layout()

# %% [markdown]
# ## 6. Unprocessed and processed acceleration
#
# Blue: processed; orange: unprocessed. Shaded: the noise (left) and signal
# (right) windows used for the SNR. Dashed red line: P arrival.

# %%
comps = [c for c in "ZNE" if unprocessed.select(component=c)]
fig, axes = plt.subplots(len(comps), 1, sharex=True, figsize=(10, 2.2 * len(comps)))
w = record.windows
for ax, comp in zip(np.atleast_1d(axes), comps, strict=True):
    after = record.stream.select(component=comp)
    if after:
        ax.plot(
            after[0].times(reftime=p_time), after[0].data, lw=0.6, color="C0", label="processed"
        )
    before = unprocessed.select(component=comp)[0]
    ax.plot(
        before.times(reftime=p_time),
        before.data,
        lw=0.4,
        color="C1",
        alpha=0.7,
        label="unprocessed",
    )
    if not after:
        ax.text(0.01, 0.85, "dropped: no usable band", transform=ax.transAxes, color="C3")
    ax.axvspan(w.noise_start - p_time, w.noise_end - p_time, color="0.9", zorder=0)
    ax.axvspan(w.signal_start - p_time, w.signal_end - p_time, color="C0", alpha=0.08, zorder=0)
    ax.axvline(0, color="r", ls="--", lw=0.8)
    ax.set_ylabel(f"{comp} (cm/s²)")
np.atleast_1d(axes)[0].legend(loc="upper right")
np.atleast_1d(axes)[0].set_title(f"{wfid}: acceleration")
np.atleast_1d(axes)[-1].set_xlabel("Time after P (s)")
fig.tight_layout()

# %% [markdown]
# Filtering changes acceleration little; its effect shows in displacement,
# where the unfiltered record drifts at long periods. Both records are
# integrated twice here with the same (trapezoidal) integration.

# %%
fig, axes = plt.subplots(len(comps), 1, sharex=True, figsize=(10, 2.2 * len(comps)))
for ax, comp in zip(np.atleast_1d(axes), comps, strict=True):
    for st, colour, label in (
        (record.stream, "C0", "processed"),
        (unprocessed, "C1", "unprocessed"),
    ):
        sel = st.select(component=comp)
        if not sel:
            continue
        disp = sel[0].copy().integrate().integrate()  # cm/s^2 -> cm
        ax.plot(disp.times(reftime=p_time), disp.data, lw=0.8, color=colour, label=label)
    ax.axvline(0, color="r", ls="--", lw=0.8)
    ax.set_ylabel(f"{comp} (cm)")
np.atleast_1d(axes)[0].legend(loc="upper left")
np.atleast_1d(axes)[0].set_title(f"{wfid}: displacement")
np.atleast_1d(axes)[-1].set_xlabel("Time after P (s)")
fig.tight_layout()

# %% [markdown]
# ## 7. Fourier spectra, SNR and corner frequencies
#
# Top: Fourier amplitude spectra of the whole unprocessed and processed
# records. Bottom: the Konno-Ohmachi smoothed SNR used to pick the corners
# (computed here on the unprocessed record with the chain's own windows),
# the SNR threshold, and the chosen low and high cuts.

# %%
nyquist = 0.5 * unprocessed[0].stats.sampling_rate
f_snr = snr_frequencies(nyquist)
fig, axes = plt.subplots(2, len(comps), sharex=True, figsize=(4 * len(comps), 6), squeeze=False)
for j, comp in enumerate(comps):
    before = unprocessed.select(component=comp)[0]
    f, fas = get_fourier_spectrum(before.data, before.stats.delta)
    axes[0, j].loglog(f, fas, lw=0.5, color="0.6", label="unprocessed")
    after = record.stream.select(component=comp)
    if after:
        f, fas = get_fourier_spectrum(after[0].data, after[0].stats.delta)
        axes[0, j].loglog(f, fas, lw=0.5, color="C0", label="processed")
    snr = snr_spectrum(before, record.windows, f_snr, config.processing.snr_bandwidth)
    axes[1, j].loglog(f_snr, snr, color="k", lw=1)
    axes[1, j].axhline(config.processing.snr_threshold, color="0.5", ls=":")
    if comp in record.corners:
        for ax in axes[:, j]:
            for fc in record.corners[comp]:
                ax.axvline(fc, color="C3", ls="--", lw=0.8)
    axes[0, j].set_title(comp)
    axes[1, j].set_xlabel("Frequency (Hz)")
axes[0, 0].set_ylabel("FAS (cm/s)")
axes[1, 0].set_ylabel("SNR")
axes[0, 0].legend(loc="lower left")
axes[0, 0].set_xlim(0.01, nyquist)
fig.suptitle(f"{wfid}: spectra and corner frequencies")
fig.tight_layout()

# %% [markdown]
# ## 8. Response spectrum and EAS, processed and unprocessed
#
# Shaded: the usable band, outside of which the flatfile values should not be
# used (`usable_fmin`, `usable_fmax`).

# %%
fmin, fmax = record.usable_band
fig, (ax_sd, ax_eas) = plt.subplots(1, 2, figsize=(11, 4))
ax_sd.loglog(periods, ims.loc[sd_cols, "unprocessed"], color="0.6", label="unprocessed")
ax_sd.loglog(periods, ims.loc[sd_cols, "processed"], color="C0", label="processed")
ax_sd.axvspan(1 / fmax, 1 / fmin, color="C2", alpha=0.08)
ax_sd.set_xlabel("Period (s)")
ax_sd.set_ylabel("Sd RotD50 (cm)")
ax_sd.legend()
ax_eas.loglog(freqs, ims.loc[eas_cols, "unprocessed"], color="0.6", label="unprocessed")
ax_eas.loglog(freqs, ims.loc[eas_cols, "processed"], color="C0", label="processed")
ax_eas.axvspan(fmin, fmax, color="C2", alpha=0.08)
ax_eas.set_xlabel("Frequency (Hz)")
ax_eas.set_ylabel("EAS (cm/s)")
fig.suptitle(wfid)
fig.tight_layout()

# %% [markdown]
# ## 9. Exported processed record (optional)
#
# With `[flatfile] processed_waveforms_dir` set, `wv2ff run` writes each
# processed record to `<wfid>.mseed` there. Reading it back gives the same
# stream as `record.stream` above (units cm/s², not stored in the file).

# %%
export_dir = config.flatfile.processed_waveforms_dir
if export_dir is not None and (export_dir / f"{wfid}.mseed").is_file():
    from obspy import read

    exported = read(str(export_dir / f"{wfid}.mseed"))
    for tr in exported:
        mine = record.stream.select(component=tr.stats.channel[-1])[0]
        print(tr.id, "max difference:", float(np.max(np.abs(tr.data - mine.data))))
else:
    print("No exported file for", wfid, "(processed_waveforms_dir not set or not run yet)")

# %%
plt.show()

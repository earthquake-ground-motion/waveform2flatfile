# %% [markdown]
# # Extract three-component records from a waveform2flatfile database
#
# This notebook reads the stream2segment SQLite database written by
# `wv2ff run` and gets the acceleration time series of the three components
# of one record, ready to pass to intensity measure functions that take
# `acceleration_time_series`, `time_step` and `frequencies` or `periods`.
#
# The steps:
#
# 1. list the events in the database;
# 2. load every record (one station, one instrument, all components) of an
#    event with `stream2segment.process.get_segments`;
# 3. or load one record from its flatfile `wfid`;
# 4. correct a record to acceleration in cm/s², rotated to Z, N, E;
# 5. plot it and pass the arrays to an intensity measure function.
#
# The correction in step 4 is a quick look only (demean, taper, remove the
# instrument response). The full processing chain (filtering, SNR, usable
# band) is phase 3 of the plan.
#
# Run it from the repository root with the `explore` group installed:
#
# ```console
# uv run --group explore jupyter lab examples/notebooks/extract_records.ipynb
# ```

# %%
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from obspy import Stream
from obspy.core.inventory import Inventory
from sqlalchemy import create_engine
from stream2segment.process import get_segments

# The database of the Vendenheim trial run. Paths are relative to this
# notebook's folder; change them to point at another run.
DB_PATH = Path("../vendenheim/run_trial/vendenheim.sqlite").resolve()
FLATFILE_PATH = Path("../vendenheim/run_trial/vendenheim_flatfile.csv").resolve()
DB_URL = f"sqlite:///{DB_PATH}"
print(DB_URL, DB_PATH.is_file())

# `get_segments` needs an Engine: passing the URL string fails in the current
# stream2segment (it creates an engine but then inspects the string).
engine = create_engine(DB_URL)

# %% [markdown]
# ## 1. Events in the database
#
# `id` is the database's own event id, used to select records below.
# `eventid` is the catalogue id, which the flatfile uses in `event_id` and
# `wfid`. `n_records` counts components (one row per channel).


# %%
def list_events(db_path: Path) -> pd.DataFrame:
    query = """
        SELECT e.id, e.eventid, e.time, e.magnitude, e.mag_type,
               e.latitude, e.longitude, e.depth_km, COUNT(m.id) AS n_records
        FROM event e
        JOIN segment s ON s.event_id = e.id
        JOIN miniseed m ON m.id = s.id
        GROUP BY e.id
        ORDER BY e.magnitude DESC
    """
    with sqlite3.connect(db_path) as conn:
        return pd.read_sql_query(query, conn, parse_dates=["time"])


events = list_events(DB_PATH)
events.head(10)

# %% [markdown]
# ## 2. All records of one event
#
# `get_segments(..., group_components=True)` yields one
# `(stream, inventory, event)` tuple per station record: `stream` holds
# every component of one instrument (e.g. HNZ, HNN, HNE), `inventory` is the
# station's StationXML (or None), `event` the QuakeML (or None).
# `trace.stats.segment_metadata` carries the event and station metadata,
# including the theoretical P `arrival_time`.
#
# Selections are expressions on segment attributes, as strings, e.g.
# `{"event_id": "=12"}`, `{"network_code": "=FR"}`,
# `{"event_magnitude": ">=3"}`, `{"event_distance_km": "<=50"}`.


# %%
def load_records(engine, selection: dict[str, str]):
    """List of (stream, inventory, event) tuples, one per station record."""
    return list(get_segments(engine, selection, group_components=True))


largest = events.iloc[0]
records = load_records(engine, {"event_id": f"={largest['id']}"})
print(f"{largest['eventid']} M{largest['magnitude']}: {len(records)} records")
for stream, inventory, _ in records[:10]:
    meta = stream[0].stats.segment_metadata
    print(
        f"{meta.network_code}.{meta.station_code}.{meta.location_code}."
        f"{meta.channel_code[:2]}  {len(stream)} trace(s)  "
        f"{meta.event_distance_km:6.1f} km  StationXML: {inventory is not None}"
    )

# %% [markdown]
# ## 3. One record from its flatfile `wfid`
#
# `wfid` is `<event_id>_<network>.<station>.<location>.<instrument>`.


# %%
def load_record(engine, db_path: Path, wfid: str):
    """The (stream, inventory, event) tuple of one flatfile row."""
    event_id, nslc = wfid.rsplit("_", 1)  # event ids may contain "_" themselves
    net, sta, loc, instrument = nslc.split(".")
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT id FROM event WHERE eventid = ?", (event_id,)).fetchone()
    if row is None:
        raise KeyError(f"event {event_id} not in {db_path}")
    selection = {"event_id": f"={row[0]}", "network_code": f"={net}", "station_code": f"={sta}"}
    for stream, inventory, event in get_segments(engine, selection, group_components=True):
        meta = stream[0].stats.segment_metadata
        if meta.location_code == loc and meta.channel_code[:2] == instrument:
            return stream, inventory, event
    raise KeyError(f"no record {wfid}")


flatfile = pd.read_csv(FLATFILE_PATH, dtype={"location": str}, keep_default_na=False)
wfid = flatfile.sort_values("repi")["wfid"].iloc[0]  # the closest record
stream, inventory, event = load_record(engine, DB_PATH, wfid)
print(wfid)
print(stream)

# %% [markdown]
# ## 4. Acceleration in cm/s², components Z, N, E
#
# `to_acceleration` merges gaps, removes the instrument response to
# acceleration (m/s²), rotates "1"/"2" components to N/E, converts to cm/s²
# and trims the components to a common time span. Without StationXML the
# data are taken to be pre-corrected acceleration in m/s².
#
# `components` returns plain numpy arrays and the time step, which is what
# the intensity measure functions take.


# %%
def to_acceleration(stream: Stream, inventory: Inventory | None) -> Stream:
    st = stream.copy()
    st.merge(method=1, fill_value=0)
    st.detrend("demean")
    st.taper(max_percentage=0.05, type="cosine")
    if inventory is not None:
        nyquist = 0.5 * min(tr.stats.sampling_rate for tr in st)
        pre_filt = (0.02, 0.05, 0.8 * nyquist, 0.9 * nyquist)
        st.remove_response(inventory=inventory, output="ACC", pre_filt=pre_filt)
        st.rotate("->ZNE", inventory=inventory)
    for tr in st:
        tr.data = tr.data.astype(np.float64) * 100.0  # m/s^2 -> cm/s^2
    start = max(tr.stats.starttime for tr in st)
    end = min(tr.stats.endtime for tr in st)
    st.trim(start, end)
    return st


def components(st: Stream) -> tuple[dict[str, np.ndarray], float]:
    """{"Z": ..., "N": ..., "E": ...} acceleration arrays (cm/s^2) and time step (s)."""
    deltas = {tr.stats.delta for tr in st}
    if len(deltas) != 1:
        raise ValueError(f"components have different sampling: {deltas}")
    npts = min(tr.stats.npts for tr in st)
    arrays = {tr.stats.channel[-1]: tr.data[:npts] for tr in st}
    return arrays, deltas.pop()


acc_stream = to_acceleration(stream, inventory)
acc, time_step = components(acc_stream)
print({k: v.shape for k, v in acc.items()}, f"time_step = {time_step} s")
print({k: f"peak {np.abs(v).max():.3g} cm/s²" for k, v in acc.items()})

# %% [markdown]
# ## 5. Plot, then call an intensity measure function

# %%
meta = stream[0].stats.segment_metadata
t0 = acc_stream[0].stats.starttime
t = np.arange(len(next(iter(acc.values())))) * time_step
p_arrival = meta.arrival_time.timestamp() - t0.timestamp

fig, axes = plt.subplots(len(acc), 1, sharex=True, figsize=(10, 6))
for ax, (comp, data) in zip(
    axes, sorted(acc.items(), key=lambda kv: "ZNE".find(kv[0])), strict=True
):
    ax.plot(t, data, lw=0.6)
    ax.axvline(p_arrival, color="r", ls="--", lw=0.8)
    ax.set_ylabel(f"{comp} (cm/s²)")
axes[0].set_title(wfid)
axes[-1].set_xlabel(f"time after {t0} (s)")
plt.tight_layout()


# %%
# Example call with a function of the agreed shape. Replace it with your own,
# e.g. `from waveform2flatfile.ims.fourier import fourier_amplitude_spectrum`.
def fourier_amplitude_spectrum(
    acceleration_time_series: np.ndarray, time_step: float, frequencies: np.ndarray
) -> np.ndarray:
    """|FFT| * time_step (cm/s), linearly interpolated at `frequencies`."""
    spectrum = np.abs(np.fft.rfft(acceleration_time_series)) * time_step
    fft_freqs = np.fft.rfftfreq(len(acceleration_time_series), time_step)
    return np.interp(frequencies, fft_freqs, spectrum, left=np.nan, right=np.nan)


frequencies = np.logspace(-2, 2, 100)
fas = {c: fourier_amplitude_spectrum(acc[c], time_step, frequencies) for c in ("N", "E")}
fig, ax = plt.subplots(figsize=(6, 4))
for c, values in fas.items():
    ax.loglog(frequencies, values, label=c)
ax.set_xlabel("frequency (Hz)")
ax.set_ylabel("FAS (cm/s)")
ax.legend()

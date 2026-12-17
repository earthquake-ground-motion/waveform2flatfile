"""Export of processed records to miniSEED, one file per `wfid`.

Enabled by `[flatfile] processed_waveforms_dir`. Each file holds the
processed components of one record (N, E and Z if it passed the SNR test):
filtered acceleration in cm/s^2, stored as 64-bit floats. miniSEED has no
units field, so the units are only documented here and in the template.
Files are overwritten when a run processes the same record again.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from obspy import Stream

PROCESSED_UNITS = "cm/s^2"
"""Units of the exported records."""


def processed_waveform_path(directory: str | Path, wfid: str) -> Path:
    """`<directory>/<wfid>.mseed`, with path separators in the wfid replaced by "_"."""
    name = wfid.replace("/", "_").replace("\\", "_")
    return Path(directory) / f"{name}.mseed"


def write_processed_waveforms(stream: Stream, directory: str | Path, wfid: str) -> Path:
    """Write `stream` (processed acceleration, cm/s^2) to `<directory>/<wfid>.mseed`."""
    path = processed_waveform_path(directory, wfid)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = Stream([tr.copy() for tr in stream])
    for tr in out:
        tr.data = np.ascontiguousarray(tr.data, dtype=np.float64)
        tr.stats.pop("segment_metadata", None)
        tr.stats.pop("units", None)
    out.write(str(path), format="MSEED", encoding="FLOAT64")
    return path

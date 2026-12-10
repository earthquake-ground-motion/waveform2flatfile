"""waveform2flatfile: seismic waveforms to a ground motion flatfile.

Downloads records from FDSN web services (through stream2segment) or ingests
local miniSEED folders, processes them, computes ground motion intensity
measures and writes one flatfile row per 3-component station record.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("waveform2flatfile")
except PackageNotFoundError:  # running from a source tree without install
    __version__ = "0.0.0"

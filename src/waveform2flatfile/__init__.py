"""waveform2flatfile: seismic waveforms to a ground motion flatfile.

Downloads records from FDSN web services (through stream2segment) or reads
processed local miniSEED records, processes them, computes ground motion
intensity measures and writes one flatfile row per station record.

`waveform2flatfile.pipeline.run` runs the whole workflow from Python; the
`wv2ff` command (`waveform2flatfile.cli`) runs it from the shell. The user
guide of the documentation describes the configuration, the processing
workflow and the flatfile columns.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("waveform2flatfile")
except PackageNotFoundError:  # running from a source tree without install
    __version__ = "0.0.0"

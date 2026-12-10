"""Data sources that fill the stream2segment database.

Importing this package registers the built-in sources.
"""

from waveform2flatfile.sources import fdsn, local_mseed  # noqa: F401  (registration)
from waveform2flatfile.sources.base import SOURCES, Source

__all__ = ["SOURCES", "Source"]

"""Source protocol and registry."""

from __future__ import annotations

from typing import Protocol

from waveform2flatfile.config.schema import Config, SourceConfig
from waveform2flatfile.registry import Registry


class Source(Protocol):
    """A data source of records for the flatfile.

    Implementations are classes constructed with `(source_config, config)` and
    exposing `populate()`. By default a source writes raw records into the
    stream2segment database: after `populate()` every new record must be
    readable by `stream2segment.process` like a downloaded one. A source with
    `uses_database = False` instead yields finished flatfile rows from
    `rows(row_config)` (see `local_mseed`).
    """

    def __init__(self, source: SourceConfig, config: Config) -> None: ...

    def populate(self) -> int:
        """Fill the database; return the stream2segment exit code (0 = success).

        File-based sources only check that their input exists.
        """
        ...


SOURCES: Registry[type[Source]] = Registry("source")
"""Registered source classes by `type`: "fdsn", "fdsn_site", "local_mseed"."""

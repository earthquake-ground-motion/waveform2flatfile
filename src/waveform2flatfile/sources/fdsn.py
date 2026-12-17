"""FDSN sources: download from public networks via stream2segment.

Two source types are registered:

* ``fdsn``: event-first, exactly as stream2segment works. The
  ``[sources.download]`` table is merged over stream2segment's
  ``download.yaml`` template and passed to ``stream2segment.download``.
* ``fdsn_site``: station-first, for site studies. Stations within
  ``station_radius_km`` of a site are found first (FDSN station services);
  then every event within ``event_radius_km`` of any of those stations is
  downloaded. stream2segment has no geographic filter on stations, so the
  station list found here is passed to it explicitly and saved to
  ``<workdir>/<source name>.stations.csv`` so that processing keeps only those
  stations.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from obspy.geodetics import kilometers2degrees

from waveform2flatfile.config.s2s_yaml import build_download_config, write_download_yaml
from waveform2flatfile.config.schema import Config, ConfigError, SourceConfig
from waveform2flatfile.sources.base import SOURCES

logger = logging.getLogger(__name__)

# stream2segment event-query keys that must be cleared when the event search is
# a circle around the site instead of the template's bounding box
_BOX_KEYS = ("minlatitude", "maxlatitude", "minlongitude", "maxlongitude")


def ensure_db_dir(db_url: str) -> None:
    """Create the parent directory of a SQLite database file if needed."""
    prefix = "sqlite:///"
    if db_url.startswith(prefix) and db_url != f"{prefix}:memory:":
        Path(db_url[len(prefix) :]).parent.mkdir(parents=True, exist_ok=True)


def run_s2s_download(yaml_path: Path, verbose: bool = True) -> int:
    """Run a stream2segment download; return its exit code (0 = success)."""
    from stream2segment.download.main import download  # lazy: heavy import

    return download(str(yaml_path), log2file=True, verbose=verbose)


@SOURCES.register("fdsn")
class FDSNSource:
    """Event-first download, configured by the ``[sources.download]`` table."""

    def __init__(self, source: SourceConfig, config: Config) -> None:
        self.source = source
        self.config = config

    @property
    def yaml_path(self) -> Path:
        """The merged download YAML, `<workdir>/<name>.download.yaml`."""
        return self.config.run.workdir / f"{self.source.name}.download.yaml"

    @property
    def stations_path(self) -> Path | None:
        """CSV of the stations to keep in processing (None = keep all)."""
        return None

    def _template(self) -> Path | None:
        template = self.source.options.get("template")
        if template is not None and self.config.source_file is not None:
            return (self.config.source_file.parent / template).resolve()
        return template

    def download_config(self) -> dict[str, Any]:
        """The stream2segment download configuration: template + overrides."""
        return build_download_config(
            overrides=self.source.options.get("download", {}),
            db_url=self.config.run.db,
            template=self._template(),
        )

    def prepare(self) -> Path:
        """Write the merged stream2segment download YAML and return its path."""
        ensure_db_dir(self.config.run.db)
        return write_download_yaml(self.download_config(), self.yaml_path)

    def populate(self) -> int:
        """Run the stream2segment download; `RuntimeError` if it fails."""
        code = run_s2s_download(self.prepare())
        if code != 0:
            raise RuntimeError(
                f"source '{self.source.name}': stream2segment download failed (exit {code})"
            )
        return code


@dataclass(frozen=True, slots=True)
class Station:
    """A station found by `discover_stations`."""

    network: str
    station: str
    latitude: float
    longitude: float
    elevation: float


def discover_stations(
    data_urls: list[str],
    latitude: float,
    longitude: float,
    radius_km: float,
    starttime: Any,
    endtime: Any,
    channels: list[str],
) -> list[Station]:
    """Stations with matching channels within `radius_km` of a site.

    `data_urls` uses stream2segment's names: "eida" (EIDA routing), "iris",
    or any FDSN base URL. Results from all services are merged.
    """
    from obspy import UTCDateTime
    from obspy.clients.fdsn import Client, RoutingClient

    found: dict[tuple[str, str], Station] = {}
    for url in data_urls:
        if url == "eida":
            client = RoutingClient("eida-routing")
        elif url == "iris":
            client = Client("IRIS")
        else:
            client = Client(url)
        try:
            inv = client.get_stations(
                latitude=latitude,
                longitude=longitude,
                maxradius=kilometers2degrees(radius_km),
                starttime=UTCDateTime(starttime),
                endtime=UTCDateTime(endtime),
                channel=",".join(channels),
                level="station",
            )
        except Exception as exc:  # FDSNNoDataException and network errors
            logger.warning("station query to %s returned nothing: %s", url, exc)
            continue
        for net in inv:
            for sta in net:
                key = (net.code, sta.code)
                if key not in found:
                    found[key] = Station(
                        net.code, sta.code, sta.latitude, sta.longitude, sta.elevation
                    )
    return sorted(found.values(), key=lambda s: (s.network, s.station))


def write_stations(stations: list[Station], path: Path) -> Path:
    """Write the station list as CSV (network, station, latitude, longitude, elevation)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["network", "station", "latitude", "longitude", "elevation"])
        for s in stations:
            writer.writerow([s.network, s.station, s.latitude, s.longitude, s.elevation])
    return path


def read_stations(path: Path) -> set[tuple[str, str]]:
    """(network, station) pairs from a stations CSV written by `write_stations`."""
    with Path(path).open(newline="") as fh:
        return {(row["network"], row["station"]) for row in csv.DictReader(fh)}


@SOURCES.register("fdsn_site")
class FDSNSiteSource(FDSNSource):
    """Station-first download around a site.

    Required options: ``latitude``, ``longitude``, ``starttime``, ``endtime``.
    Optional: ``station_radius_km`` (100), ``event_radius_km`` (150),
    ``minmagnitude``, ``channels`` (default: ``[processing] instruments`` + "?"),
    ``data_url`` (["eida", "iris"]), ``events_url``, ``template``, and a
    ``download`` table of further stream2segment overrides.
    """

    def __init__(self, source: SourceConfig, config: Config) -> None:
        super().__init__(source, config)
        opts = source.options
        for key in ("latitude", "longitude", "starttime", "endtime"):
            if key not in opts:
                raise ConfigError(f"source '{source.name}': missing '{key}'")
        self.latitude = float(opts["latitude"])
        self.longitude = float(opts["longitude"])
        self.station_radius_km = float(opts.get("station_radius_km", 100.0))
        self.event_radius_km = float(opts.get("event_radius_km", 150.0))
        if self.station_radius_km <= 0 or self.event_radius_km <= 0:
            raise ConfigError(f"source '{source.name}': radii must be > 0")
        self.channels = list(
            opts.get("channels", [f"{code}?" for code in config.processing.instruments])
        )
        self.data_url = list(opts.get("data_url", ["eida", "iris"]))

    @property
    def stations_path(self) -> Path:
        """`<workdir>/<name>.stations.csv`: the stations kept in processing."""
        return self.config.run.workdir / f"{self.source.name}.stations.csv"

    def download_config(self, stations: list[Station] | None = None) -> dict[str, Any]:
        """Download configuration for the events around `stations`."""
        opts = self.source.options
        overrides: dict[str, Any] = dict(opts.get("download", {}))
        overrides.update(
            starttime=opts["starttime"],
            endtime=opts["endtime"],
            channel=self.channels,
            data_url=self.data_url,
            # constant radius (degrees) between each event and its stations
            search_radius={"min": 0, "max": kilometers2degrees(self.event_radius_km)},
            events_extra_params={
                "latitude": self.latitude,
                "longitude": self.longitude,
                # any event within event_radius of a station within
                # station_radius of the site lies within their sum of the site
                "maxradius": kilometers2degrees(self.station_radius_km + self.event_radius_km),
            },
        )
        for key in ("minmagnitude", "maxmagnitude", "events_url", "mindepth", "maxdepth"):
            if key in opts:
                overrides[key] = opts[key]
        if stations is not None:
            overrides["network"] = sorted({s.network for s in stations})
            overrides["station"] = sorted({s.station for s in stations})
            overrides["location"] = "*"

        merged = build_download_config(
            overrides=overrides, db_url=self.config.run.db, template=self._template()
        )
        # replace (not merge) the template's magnitude-dependent radius, and
        # drop its event bounding box in favour of the circle above
        merged["search_radius"] = overrides["search_radius"]
        # (stream2segment requires these keys to exist; null disables them)
        for key in _BOX_KEYS:
            merged[key] = None
        # the template's example depth and magnitude limits (e.g. mindepth: 1)
        # would silently drop shallow or small induced events: keep only what
        # this source sets explicitly
        for key in ("mindepth", "maxdepth", "minmagnitude", "maxmagnitude"):
            if key not in opts and key not in opts.get("download", {}):
                merged[key] = None
        return merged

    def prepare(self) -> Path:
        """Find the stations, save their list and write the download YAML."""
        stations = discover_stations(
            self.data_url,
            self.latitude,
            self.longitude,
            self.station_radius_km,
            self.source.options["starttime"],
            self.source.options["endtime"],
            self.channels,
        )
        if not stations:
            raise RuntimeError(
                f"source '{self.source.name}': no stations within "
                f"{self.station_radius_km:g} km of the site"
            )
        logger.info("%s: %d stations found", self.source.name, len(stations))
        write_stations(stations, self.stations_path)
        ensure_db_dir(self.config.run.db)
        return write_download_yaml(self.download_config(stations), self.yaml_path)

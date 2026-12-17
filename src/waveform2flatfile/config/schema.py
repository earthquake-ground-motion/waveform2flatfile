"""Typed representation of a waveform2flatfile TOML configuration.

Each TOML table maps to one frozen dataclass:

| TOML table              | Dataclass                  |
|-------------------------|----------------------------|
| `[run]`                 | `RunConfig`                |
| `[[sources]]`           | `SourceConfig` (one each)  |
| `[processing]`          | `ProcessingConfig`         |
| `[processing.distance_window]` | `DistanceWindowConfig` |
| `[processing.energy_window]`   | `EnergyWindowConfig`   |
| `[intensity_measures]`  | `IntensityMeasureConfig`   |
| `[flatfile]`            | `FlatfileConfig`           |

`Config` holds them all. Every attribute documented below is a TOML key of
the same name; the defaults are in each class's signature (e.g.
`ProcessingConfig(instruments=..., snr_threshold=3.0, ...)`) and in the
example configuration of the user guide (Configuration page). Validation that only needs the
values themselves lives here (in `__post_init__`, raising `ConfigError`);
anything that needs the file system (path resolution) lives in
`waveform2flatfile.config.loader`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


class ConfigError(ValueError):
    """Raised when a configuration value is missing or invalid."""


@dataclass(frozen=True, slots=True)
class Grid:
    """A frequency or period grid, given explicitly or as min/max/num/spacing.

    In TOML, either a list of values or a table:

    ```toml
    sd_periods = [0.1, 0.2, 0.5, 1.0]
    fas_frequencies = { min = 0.1, max = 50.0, num = 100, spacing = "log" }
    ```
    """

    values: tuple[float, ...]
    """The grid values, positive and strictly increasing."""

    @classmethod
    def from_toml(cls, value: Any, name: str) -> Grid:
        """Build a grid from its TOML value.

        Parameters:

        - `value`: a list of values, or a table with `min`, `max`, `num` and
          optionally `spacing` (`"log"`, the default, or `"linear"`).
        - `name`: the TOML key, used in error messages.

        Raises `ConfigError` if the table is incomplete or the values are not
        positive and strictly increasing.
        """
        if isinstance(value, (list, tuple)):
            vals = np.asarray(value, dtype=float)
        elif isinstance(value, dict):
            try:
                vmin, vmax, num = float(value["min"]), float(value["max"]), int(value["num"])
            except KeyError as exc:
                raise ConfigError(f"{name}: missing key {exc} (need min, max, num)") from None
            spacing = value.get("spacing", "log")
            if spacing == "log":
                if vmin <= 0:
                    raise ConfigError(f"{name}: min must be > 0 for log spacing")
                vals = np.geomspace(vmin, vmax, num)
            elif spacing == "linear":
                vals = np.linspace(vmin, vmax, num)
            else:
                raise ConfigError(f"{name}: spacing must be 'log' or 'linear', got {spacing!r}")
        else:
            raise ConfigError(f"{name}: expected a list or a {{min, max, num}} table")
        if vals.size == 0 or np.any(vals <= 0) or np.any(np.diff(vals) <= 0):
            raise ConfigError(f"{name}: values must be positive and strictly increasing")
        return cls(tuple(float(v) for v in vals))

    def __len__(self) -> int:
        return len(self.values)


@dataclass(frozen=True, slots=True)
class RunConfig:
    """`[run]`: where the run keeps its files."""

    workdir: Path
    """Working directory for the merged stream2segment YAML, the station
    lists, the downloaded Vs30 table and the logs (`process.log`). Default
    `./wv2ff_run`, relative to the config file."""
    db: str | None
    """stream2segment database URL: `sqlite:///path/to/file.sqlite` (relative
    paths are resolved against the config file's folder) or a Postgres URL.
    Required unless every source is file-based (`local_mseed`), then None."""


@dataclass(frozen=True, slots=True)
class SourceConfig:
    """One `[[sources]]` entry. `options` holds every key except `type` and `name`."""

    type: str
    """Registered source type: `"fdsn"`, `"fdsn_site"` or `"local_mseed"`
    (see `waveform2flatfile.sources`)."""
    name: str
    """Unique name of the source, used in logs and file names. Default
    `<type>_<index>`."""
    options: dict[str, Any] = field(default_factory=dict)
    """The source's own keys, checked by the source class."""


@dataclass(frozen=True, slots=True)
class DistanceWindowConfig:
    """Distance-based noise and signal windows (Altindal).

    Window length = `before` + Rhypo / `lg_vel` + `after` (s), rounded up and
    clipped to [`min_duration`, `max_duration`]. The noise window ends and the
    signal window starts `before` s ahead of the P arrival; both have that length.
    """

    before: float = 5.0
    """Seconds before the P arrival at which the signal window starts."""
    after: float = 15.0
    """Seconds added to the Lg travel time."""
    lg_vel: float = 3.0
    """Lg velocity (km/s) for the travel time Rhypo / `lg_vel`."""
    min_duration: float = 30.0
    """Shortest window (s)."""
    max_duration: float = 115.0
    """Longest window (s)."""

    def __post_init__(self) -> None:
        if self.lg_vel <= 0:
            raise ConfigError("processing.distance_window.lg_vel must be positive")
        if not 0 < self.min_duration <= self.max_duration:
            raise ConfigError("processing.distance_window: need 0 < min_duration <= max_duration")


@dataclass(frozen=True, slots=True)
class EnergyWindowConfig:
    """Energy-based noise and signal windows (Bindi).

    The signal window spans `energy_range` of the cumulative squared
    acceleration (both horizontals summed) after P + `arrival_shift`; the noise
    window has the same length and ends at P + `arrival_shift`.
    """

    arrival_shift: float = -2.0
    """Shift (s) applied to the P arrival; negative is earlier."""
    energy_range: tuple[float, float] = (0.1, 0.9)
    """Fractions of the total energy bounding the signal window."""

    def __post_init__(self) -> None:
        lo, hi = self.energy_range
        if not 0 <= lo < hi <= 1:
            raise ConfigError(
                "processing.energy_window.energy_range must be [a, b], 0 <= a < b <= 1"
            )


SNR_WINDOW_METHODS = ("distance", "energy")
"""Allowed values of `ProcessingConfig.snr_window`."""


@dataclass(frozen=True, slots=True)
class ProcessingConfig:
    """`[processing]`: record selection, processing chain and filtering.

    See `waveform2flatfile.processing` for how each setting is used.
    """

    instruments: tuple[str, ...] = ("HN", "HL", "HG", "HH", "BH", "EH")
    """Band + instrument codes of the channels to process: strong-motion
    accelerometers, broadband and short-period velocity sensors."""
    snr_threshold: float = 3.0
    """Minimum signal-to-noise ratio of the smoothed Fourier spectra."""
    filter_corners: int = 2
    """Butterworth filter order."""
    acausal: bool = True
    """Zero-phase (acausal) filtering."""
    multi_process: bool | int = False
    """Process records in parallel: `true` for all CPUs, an integer for that
    many processes, `false` for one."""
    snr_window: str = "distance"
    """Noise and signal windows: "distance" (Altindal) or "energy" (Bindi)."""
    snr_bandwidth: float = 40.0
    """Konno-Ohmachi bandwidth for the SNR spectra."""
    taper_fraction: float = 0.05
    """Hann taper at each end before response removal, as a fraction of the record."""
    water_level: float = 100.0
    """Water level (dB) of the response deconvolution."""
    saturation_bits: int = 24
    """Digitiser bit depth: full scale is 2^(bits-1) counts."""
    saturation_fraction: float = 0.8
    """Records peaking at or above this fraction of full scale are skipped."""
    lowcut_min: float = 0.05
    """Lowest allowed low-cut corner frequency (Hz)."""
    magnitude_lowcut: bool = True
    """Raise the low-cut floor with magnitude (0.4, 0.2, 0.1, 0.05 Hz; Bindi)."""
    highcut_max: float = 30.0
    """Highest allowed high-cut corner frequency (Hz)."""
    highcut_nyquist_fraction: float = 0.9
    """Highest allowed high-cut corner frequency as a fraction of Nyquist."""
    distance_window: DistanceWindowConfig = field(default_factory=DistanceWindowConfig)
    """`[processing.distance_window]`, used when `snr_window = "distance"`."""
    energy_window: EnergyWindowConfig = field(default_factory=EnergyWindowConfig)
    """`[processing.energy_window]`, used when `snr_window = "energy"`."""

    def __post_init__(self) -> None:
        if self.snr_window not in SNR_WINDOW_METHODS:
            raise ConfigError(
                f"processing.snr_window must be one of {SNR_WINDOW_METHODS}, "
                f"got {self.snr_window!r}"
            )
        for name in ("taper_fraction", "saturation_fraction", "highcut_nyquist_fraction"):
            value = getattr(self, name)
            if not 0 < value <= 1:
                raise ConfigError(f"processing.{name} must be in (0, 1], got {value}")
        if self.taper_fraction > 0.5:
            raise ConfigError("processing.taper_fraction must be at most 0.5")
        for name in ("snr_threshold", "snr_bandwidth", "lowcut_min", "highcut_max"):
            if getattr(self, name) <= 0:
                raise ConfigError(f"processing.{name} must be positive")
        if self.filter_corners < 1:
            raise ConfigError("processing.filter_corners must be at least 1")
        if not 2 <= self.saturation_bits <= 32:
            raise ConfigError("processing.saturation_bits must be between 2 and 32")
        if self.lowcut_min >= self.highcut_max:
            raise ConfigError("processing.lowcut_min must be below highcut_max")

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> ProcessingConfig:
        """Build from a TOML table or `dataclasses.asdict` output."""
        values = dict(values)
        if "instruments" in values:
            values["instruments"] = tuple(values["instruments"])
        sub = {"distance_window": DistanceWindowConfig, "energy_window": EnergyWindowConfig}
        for key, sub_cls in sub.items():
            if key in values:
                table = values[key]
                if not isinstance(table, dict):
                    raise ConfigError(f"[processing.{key}] must be a table")
                table = dict(table)
                if "energy_range" in table:
                    table["energy_range"] = tuple(float(v) for v in table["energy_range"])
                try:
                    values[key] = sub_cls(**table)
                except TypeError as exc:
                    raise ConfigError(f"[processing.{key}]: {exc}") from None
        try:
            return cls(**values)
        except TypeError as exc:
            raise ConfigError(f"[processing]: {exc}") from None


# Default grids, used when `[intensity_measures]` does not set them.
# Default frequency set based on Bayless & Abrahamson (2019)
_DEFAULT_FAS_FREQUENCIES = [
    0.100000,
    0.102329,
    0.104713,
    0.107152,
    0.109648,
    0.112202,
    0.114815,
    0.117490,
    0.120226,
    0.123027,
    0.125893,
    0.128825,
    0.131826,
    0.134896,
    0.138038,
    0.141254,
    0.144544,
    0.147911,
    0.151356,
    0.154882,
    0.158489,
    0.162181,
    0.165959,
    0.169824,
    0.173780,
    0.177828,
    0.181970,
    0.186209,
    0.190546,
    0.194984,
    0.199526,
    0.204174,
    0.208930,
    0.213796,
    0.218776,
    0.223872,
    0.229087,
    0.234423,
    0.239883,
    0.245471,
    0.251189,
    0.257040,
    0.263027,
    0.269153,
    0.275423,
    0.281838,
    0.288403,
    0.295121,
    0.301995,
    0.309030,
    0.316228,
    0.323594,
    0.331131,
    0.338844,
    0.346737,
    0.354813,
    0.363078,
    0.371535,
    0.380189,
    0.389045,
    0.398107,
    0.407380,
    0.416869,
    0.426580,
    0.436516,
    0.446684,
    0.457088,
    0.467735,
    0.478630,
    0.489779,
    0.501187,
    0.512861,
    0.524807,
    0.537032,
    0.549541,
    0.562341,
    0.575440,
    0.588844,
    0.602560,
    0.616595,
    0.630957,
    0.645654,
    0.660693,
    0.676083,
    0.691831,
    0.707946,
    0.724436,
    0.741310,
    0.758578,
    0.776247,
    0.794328,
    0.812830,
    0.831764,
    0.851138,
    0.870964,
    0.891251,
    0.912011,
    0.933254,
    0.954992,
    0.977237,
    1.000000,
    1.023293,
    1.047129,
    1.071519,
    1.096478,
    1.122018,
    1.148153,
    1.174897,
    1.202264,
    1.230269,
    1.258926,
    1.288250,
    1.318257,
    1.348963,
    1.380384,
    1.412537,
    1.445440,
    1.479108,
    1.513561,
    1.548816,
    1.584893,
    1.621810,
    1.659587,
    1.698244,
    1.737801,
    1.778279,
    1.819701,
    1.862087,
    1.905461,
    1.949844,
    1.995262,
    2.041738,
    2.089296,
    2.137962,
    2.187761,
    2.238721,
    2.290868,
    2.344229,
    2.398833,
    2.454709,
    2.511886,
    2.570396,
    2.630268,
    2.691535,
    2.754228,
    2.818383,
    2.884031,
    2.951209,
    3.019952,
    3.090296,
    3.162278,
    3.235937,
    3.311311,
    3.388441,
    3.467368,
    3.548134,
    3.630780,
    3.715352,
    3.801893,
    3.890451,
    3.981071,
    4.073803,
    4.168694,
    4.265795,
    4.365158,
    4.466835,
    4.570881,
    4.677351,
    4.786300,
    4.897787,
    5.011872,
    5.128613,
    5.248074,
    5.370318,
    5.495409,
    5.623413,
    5.754399,
    5.888436,
    6.025596,
    6.165949,
    6.309573,
    6.456542,
    6.606934,
    6.760828,
    6.918308,
    7.079456,
    7.244360,
    7.413103,
    7.585776,
    7.762471,
    7.943282,
    8.128304,
    8.317636,
    8.511379,
    8.709635,
    8.912507,
    9.120107,
    9.332541,
    9.549923,
    9.772372,
    10.000000,
    10.232930,
    10.471284,
    10.715192,
    10.964780,
    11.220183,
    11.481534,
    11.748973,
    12.022642,
    12.302684,
    12.589251,
    12.882492,
    13.182563,
    13.489624,
    13.803840,
    14.125370,
    14.454392,
    14.791080,
    15.135614,
    15.488170,
    15.848933,
    16.218101,
    16.595870,
    16.982440,
    17.378010,
    17.782793,
    18.197010,
    18.620870,
    19.054610,
    19.498443,
    19.952621,
    20.417380,
    20.892960,
    21.379620,
    21.877611,
    22.387210,
    22.908672,
    23.442283,
    23.988321,
    24.547080,
    25.118860,
    25.703950,
    26.302670,
    26.915340,
    27.542291,
    28.183832,
    28.840320,
    29.512094,
    30.199520,
    30.902954,
    31.622780,
    32.359363,
    33.113110,
    33.884414,
    34.673683,
    35.481334,
    36.307800,
    37.153514,
    38.018932,
    38.904510,
    39.810710,
    40.738020,
    41.686930,
    42.657940,
    43.651570,
    44.668342,
    45.708810,
    46.773500,
    47.862991,
    48.977890,
    50.118730,
    51.286144,
    52.480751,
    53.703182,
    54.954090,
    56.234130,
    57.543991,
    58.884361,
    60.255954,
    61.659500,
    63.095730,
    64.565414,
    66.069330,
    67.608283,
    69.183082,
    70.794560,
    72.443572,
    74.131004,
    75.857734,
    77.624690,
    79.432792,
    81.283030,
    83.176350,
    85.113770,
    87.096321,
    89.125100,
    91.201100,
    93.325440,
    95.499260,
    97.723724,
    100.0,
]  # Hz

# Default period set corresponds to the ESM set
_DEFAULT_SD_PERIODS = [
    0.01,
    0.02,
    0.022,
    0.025,
    0.029,
    0.03,
    0.032,
    0.035,
    0.036,
    0.04,
    0.042,
    0.044,
    0.045,
    0.046,
    0.048,
    0.05,
    0.055,
    0.06,
    0.065,
    0.067,
    0.07,
    0.075,
    0.08,
    0.085,
    0.09,
    0.095,
    0.1,
    0.11,
    0.12,
    0.13,
    0.133,
    0.14,
    0.15,
    0.16,
    0.17,
    0.18,
    0.19,
    0.2,
    0.22,
    0.24,
    0.25,
    0.26,
    0.28,
    0.29,
    0.3,
    0.32,
    0.34,
    0.35,
    0.36,
    0.38,
    0.4,
    0.42,
    0.44,
    0.45,
    0.46,
    0.48,
    0.5,
    0.55,
    0.6,
    0.65,
    0.667,
    0.7,
    0.75,
    0.8,
    0.85,
    0.9,
    0.95,
    1.0,
    1.1,
    1.2,
    1.3,
    1.4,
    1.5,
    1.6,
    1.7,
    1.8,
    1.9,
    2.0,
    2.2,
    2.4,
    2.5,
    2.6,
    2.8,
    3.0,
    3.2,
    3.4,
    3.5,
    3.6,
    3.8,
    4.0,
    4.2,
    4.4,
    4.6,
    4.8,
    5.0,
    5.5,
    6.0,
    6.5,
    7.0,
    7.5,
    8.0,
    8.5,
    9.0,
    9.5,
    10.0,
]  # s

DEFAULT_FAS_FREQUENCIES: tuple[float, ...] = tuple(_DEFAULT_FAS_FREQUENCIES)
"""Default EAS frequencies (Hz): the 301 log-spaced values from 0.1 to 100 Hz
of Bayless & Abrahamson (2019)."""
DEFAULT_SD_PERIODS: tuple[float, ...] = tuple(_DEFAULT_SD_PERIODS)
"""Default Sd periods (s): the 105 periods from 0.01 to 10 s of the ESM
flatfile."""


@dataclass(frozen=True, slots=True)
class IntensityMeasureConfig:
    """`[intensity_measures]`: grids and settings of the intensity measures.

    See `waveform2flatfile.ims` for the definitions.
    """

    fas_frequencies: Grid = field(
        default_factory=lambda: Grid.from_toml(DEFAULT_FAS_FREQUENCIES, "fas_frequencies")
    )
    """Frequencies (Hz) of the EAS columns. Default `DEFAULT_FAS_FREQUENCIES`."""
    sd_periods: Grid = field(
        default_factory=lambda: Grid.from_toml(DEFAULT_SD_PERIODS, "sd_periods")
    )
    """Periods (s) of the Sd columns. Default `DEFAULT_SD_PERIODS`."""
    damping: float = 0.05
    """Damping ratio of the oscillators for Sd."""
    bandwidth: float | None = None
    """Konno-Ohmachi smoothing bandwidth for the Fourier spectra; None: no smoothing."""
    normalize: bool = True
    """Normalise the Konno-Ohmachi window."""
    simplified: bool = False
    """Use the simplified (truncated) Konno-Ohmachi window."""
    sdrot_percentile: float = 50.0
    """Percentile over rotation angles for the RotDpp measures (50 = RotD50)."""

    def __post_init__(self) -> None:
        if not 0 < self.damping < 1:
            raise ConfigError("intensity_measures.damping must be between 0 and 1")
        if self.bandwidth is not None and self.bandwidth <= 0.0:
            raise ConfigError("intensity_measures.bandwidth must be positive")
        if not 0 <= self.sdrot_percentile <= 100:
            raise ConfigError("intensity_measures.sdrot_percentile must be between 0 and 100")


@dataclass(frozen=True, slots=True)
class FlatfileConfig:
    """`[flatfile]`: output file and its optional columns."""

    path: Path
    """Flatfile path, relative to the config file. An existing flatfile is
    merged with the new rows (one row per `wfid`)."""
    format: str = "csv"
    """Output format; only `"csv"` for now."""
    include_quality_columns: bool = True
    """Add the processing columns (corner frequencies, usable band, number of
    components, SNR flags); see `waveform2flatfile.flatfile.columns`."""
    vs30_table: Path | None = None
    """User Vs30 file; None downloads the ESM station list at each run."""
    processed_waveforms_dir: Path | None = None
    """Directory for the processed records, one miniSEED file per `wfid`; None: not saved.

    When set, the flatfile gets a `processed_waveform` column with each
    file's path relative to the flatfile's folder."""

    def __post_init__(self) -> None:
        if self.format != "csv":
            raise ConfigError("flatfile.format must be 'csv' (the only format supported)")


@dataclass(frozen=True, slots=True)
class Config:
    """The whole configuration of one waveform2flatfile run."""

    source_file: Path | None
    """The TOML file the configuration was read from; None if built in code."""
    run: RunConfig
    """`[run]`."""
    sources: tuple[SourceConfig, ...]
    """The `[[sources]]` entries, in order."""
    processing: ProcessingConfig
    """`[processing]`."""
    intensity_measures: IntensityMeasureConfig
    """`[intensity_measures]`."""
    flatfile: FlatfileConfig
    """`[flatfile]`."""

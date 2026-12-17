# Configuration

A run is described by one TOML file. `wv2ff init <directory>` writes the
documented example below, and `wv2ff validate <config.toml>` checks a file and
summarises the run. Relative paths in the file are resolved against the
file's folder.

## Tables

| Table | Purpose | Reference |
|-------|---------|-----------|
| `[run]` | Working directory and stream2segment database | [`RunConfig`][waveform2flatfile.config.schema.RunConfig] |
| `[[sources]]` | Where the records come from, one entry per source, run in order | [Data sources](sources.md) |
| `[processing]` | Instruments, processing chain, SNR and filter settings | [`ProcessingConfig`][waveform2flatfile.config.schema.ProcessingConfig], [Processing workflow](processing.md) |
| `[processing.distance_window]` | Noise/signal windows by distance | [`DistanceWindowConfig`][waveform2flatfile.config.schema.DistanceWindowConfig] |
| `[processing.energy_window]` | Noise/signal windows by energy | [`EnergyWindowConfig`][waveform2flatfile.config.schema.EnergyWindowConfig] |
| `[intensity_measures]` | Frequencies, periods, damping, smoothing | [`IntensityMeasureConfig`][waveform2flatfile.config.schema.IntensityMeasureConfig], [Intensity measures](intensity-measures.md) |
| `[flatfile]` | Output path, optional columns, Vs30, processed waveforms | [`FlatfileConfig`][waveform2flatfile.config.schema.FlatfileConfig], [Flatfile columns](flatfile.md) |

Every key of `[processing]`, `[intensity_measures]` and `[flatfile]` is
optional except `[flatfile] path`. The defaults are those of the example below
and of the class signatures in [`schema`][waveform2flatfile.config.schema],
where every key is documented. Unknown keys are errors.

Frequency and period grids are given either as a list or as a table:

```toml
sd_periods = [0.1, 0.2, 0.5, 1.0]
fas_frequencies = { min = 0.1, max = 50.0, num = 100, spacing = "log" }
```

## Example configuration

The template written by `wv2ff init`, with every option and its default:

```toml
--8<-- "src/waveform2flatfile/templates/config.toml"
```

## Using the configuration in Python

```python
from waveform2flatfile.config import load_config
from waveform2flatfile.pipeline import run

config = load_config("my_run/config.toml")
config.processing.snr_window  # "distance"
summary = run(config)  # download, process, write the flatfile
```

See [`load_config`][waveform2flatfile.config.loader.load_config] and
[`run`][waveform2flatfile.pipeline.run].

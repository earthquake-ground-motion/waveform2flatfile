# API reference

These pages are generated from the docstrings of the `waveform2flatfile`
package. The [user guide](../guide/configuration.md) explains how the pieces
fit together; start with [`pipeline`](pipeline.md), which runs the whole
workflow, or [`config`](config.md) for the configuration objects.

| Package / module | Contents |
|------------------|----------|
| [`pipeline`](pipeline.md) | Run orchestration: sources, database, processing, flatfile |
| [`cli`](cli.md) | The `wv2ff` command |
| [`config`](config.md) | TOML loading and validation, stream2segment YAML |
| [`sources`](sources.md) | FDSN downloads and processed miniSEED records |
| [`processing`](processing.md) | The record processing chain |
| [`ims`](ims.md) | Intensity measures |
| [`flatfile`](flatfile.md) | Column layout, rows, miniSEED export, CSV writer |
| [`metadata`](metadata.md) | Distances, event and site (Vs30) metadata |
| [`registry`](registry.md) | Name → plugin registry for sources and intensity measures |

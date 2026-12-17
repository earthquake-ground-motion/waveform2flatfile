# Command line

The `wv2ff` command runs the whole workflow. With uv, run it as
`uv run wv2ff ...`; `wv2ff --help` and `wv2ff <command> --help` list the
options.

| Command | What it does |
|---------|--------------|
| `wv2ff init DIRECTORY [--force]` | Write the documented example `config.toml` into DIRECTORY |
| `wv2ff validate CONFIG` | Check CONFIG and print a summary: database, sources, grids, flatfile columns |
| `wv2ff run CONFIG [--no-download]` | Download (or ingest), process and write the flatfile; `--no-download` only rebuilds the flatfile from the database |
| `wv2ff download CONFIG` | Only fill the database from the sources |
| `wv2ff download-vs30 OUTPUT [--url URL]` | Save the ESM station list as a Vs30 CSV, to edit and use as `[flatfile] vs30_table` |
| `wv2ff --version` | Print the version |

A typical session:

```console
$ uv run wv2ff init my_run
Wrote my_run/config.toml
$ uv run wv2ff validate my_run/config.toml
Config:    /path/to/my_run/config.toml
Workdir:   /path/to/my_run/wv2ff_run
Database:  sqlite:////path/to/my_run/wv2ff_run/wv2ff.sqlite
Source:    public (fdsn)
Grids:     301 FAS frequencies, 105 Sd periods, damping 0.05
Flatfile:  /path/to/my_run/wv2ff_run/flatfile.csv (csv, 442 columns)
$ uv run wv2ff run my_run/config.toml
...
791 record(s) processed; /path/to/my_run/wv2ff_run/flatfile.csv now has 791 row(s)
```

The download is logged by stream2segment in the working directory; records
skipped during processing are listed with the reason in
`<workdir>/process.log`. A run can be repeated: the database keeps what was
downloaded, and the flatfile is merged (one row per record).

## Station Vs30

Station Vs30 (`vs30`, `vs30_source`, `vs30_measured`) comes from the
[ESM master station list](https://esm-db.eu/esmws/shakemap/1/masterstationlist.txt),
downloaded at each run (a copy is kept in the run directory and reused if a
later download fails). To use your own values, save the list with
`wv2ff download-vs30 vs30.csv`, edit it, and set `[flatfile] vs30_table`;
see [`read_vs30_table`][waveform2flatfile.metadata.site.read_vs30_table] for
the accepted formats.

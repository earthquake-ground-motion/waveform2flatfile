"""Flatfile layout, row construction and writing.

- `columns`: the column names and their order;
- `row`: `make_row`, the stream2segment processing function that turns one
  record into one row;
- `waveforms`: export of the processed records to miniSEED;
- `writer`: writing and merging the CSV.

The Flatfile columns page of the user guide describes every column and its
units.
"""

"""Elementary processing steps on obspy Streams (phase 3).

To be ported from `waveform_processing/process_wf.py`: `trim_stream`,
`baseline_correct`, `taper`, `restitute`, `rotate`, `zero_pad` (with the
padding removed after filtering, which the original does not do).
Components will be selected by orientation code, not by position.
"""

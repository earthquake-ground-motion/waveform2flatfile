"""Record processing, ported from the `waveform_processing` tools (phase 3).

Planned chain for one 3-component record:
trim around P -> detrend -> taper -> remove instrument response -> rotate to
ZNE -> detrend -> SNR-based corner frequencies -> pad -> acausal bandpass ->
remove padding.
"""

# Intensity measures

All are
computed from the processed record (filtered acceleration in cm/s², see
[Processing workflow](processing.md)), from the two horizontal components only.

| Columns | Units | Definition | Module |
|---------|-------|------------|--------|
| `PGA`, `PGV` | cm/s², cm/s | RotD50 peak acceleration and velocity | [`peak`][waveform2flatfile.ims.peak] |
| `EAS(<f>)` | cm/s | Effective amplitude spectrum of the horizontals | [`fourier`][waveform2flatfile.ims.fourier] |
| `Sd(<T>)` | cm | RotD50 displacement response spectrum, 5 % damping | [`response`][waveform2flatfile.ims.response] |

**RotD50** (Boore, 2010): the horizontals $a_{EW}(t)$ and $a_{NS}(t)$ are
combined at each angle $\theta = 0°, 1°, \ldots, 179°$,

$$
a_\theta(t) = a_{EW}(t)\cos\theta + a_{NS}(t)\sin\theta ,
$$

the peak $\max_t |a_\theta(t)|$ is taken at each angle, and the median over
the angles is reported. PGV uses the velocities from trapezoidal integration;
Sd uses the oscillator displacements. `[intensity_measures]
sdrot_percentile` selects another percentile.

**EAS** (as used by Bayless & Abrahamson, 2019):

$$
\mathrm{EAS}(f) = \sqrt{\tfrac{1}{2}\left(|A_{EW}(f)|^2 + |A_{NS}(f)|^2\right)},
$$

where $|A(f)|$ is the Fourier amplitude of acceleration. It is smoothed with
the Konno-Ohmachi window when `[intensity_measures] bandwidth` is set,
otherwise interpolated at `fas_frequencies`.

Importing this package registers the built-in measures in
[`INTENSITY_MEASURES`][waveform2flatfile.ims.base.INTENSITY_MEASURES]; [`base.IntensityMeasure`][waveform2flatfile.ims.base.IntensityMeasure] describes how to add one.

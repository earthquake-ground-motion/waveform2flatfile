# Processing workflow

The flatfile uses
[`process_record`][waveform2flatfile.processing.chain.process_record], which turns one
3-component record (raw counts and its StationXML inventory) into filtered
acceleration in cm/s² for the intensity measures, together with the corner
frequencies picked for each component. A record that cannot be used raises
[`RecordRejected`][waveform2flatfile.processing.quality.RecordRejected] with the reason, which
is written to `process.log`.

The processed record is not stored in the database: every run processes the
raw data again. Set `[flatfile] processed_waveforms_dir` to keep the
processed records as miniSEED files.

## Workflow

```mermaid
flowchart TD
    A[Raw record: 3 components in counts + StationXML] --> B{Components complete,<br/>no gaps, same rate?}
    B -- no --> R[Rejected: reason in process.log]
    B -- yes --> C{Saturated?}
    C -- yes --> R
    C -- no --> D[Detrend and taper]
    D --> E[Remove instrument response to acceleration]
    E --> F[Rotate to Z, N, E]
    F --> G[Noise and signal windows:<br/>by distance or by energy]
    G --> H{Windows at least 5 s?}
    H -- no --> R
    H -- yes --> I[Konno-Ohmachi smoothed SNR per component]
    I --> J[Corner frequencies per component,<br/>within the magnitude and Nyquist bounds]
    J --> K{Usable band on N and E?}
    K -- no --> R
    K -- yes --> L{Usable band on Z?}
    L -- no --> M[Drop Z, vertical_snr_ok = False]
    L -- yes --> N[Keep Z, vertical_snr_ok = True]
    M --> O[Taper, zero-pad, acausal Butterworth bandpass, remove padding]
    N --> O
    O --> P[Convert to cm/s², equal length]
    P --> Q[Intensity measures and flatfile row]
```

## Steps

| # | Step | What it does | Settings (`[processing]`) | Function(s) |
|---|------|--------------|---------------------------|-------------|
| 1 | Component check | Merge traces; reject gaps, duplicate or missing horizontals, mixed sampling rates | | [`quality.check_components`][waveform2flatfile.processing.quality.check_components] |
| 2 | Saturation | Reject if a trace peaks at or above `saturation_fraction` × 2^(`saturation_bits` − 1) counts | `saturation_bits`, `saturation_fraction` | [`quality.check_saturation`][waveform2flatfile.processing.quality.check_saturation] |
| 3 | Detrend and taper | Linear detrend, Hann taper at both ends, detrend again | `taper_fraction` | [`steps.detrend_taper`][waveform2flatfile.processing.steps.detrend_taper] |
| 4 | Response removal | Deconvolve to acceleration (m/s²), pre-filter [0.001, 1/120, 0.8 f<sub>Nyq</sub>, f<sub>Nyq</sub>] Hz | `water_level` | [`steps.remove_response`][waveform2flatfile.processing.steps.remove_response] |
| 5 | Rotation | Rotate to Z/N/E with the StationXML azimuths and dips | | [`steps.rotate_zne`][waveform2flatfile.processing.steps.rotate_zne] |
| 6 | SNR windows | Equal-length noise and signal windows around the P arrival, by distance or by energy, clipped to the record (at least 5 s each) | `snr_window`, `[processing.distance_window]`, `[processing.energy_window]` | [`windows.snr_windows`][waveform2flatfile.processing.windows.snr_windows], [`windows.distance_windows`][waveform2flatfile.processing.windows.distance_windows], [`windows.energy_windows`][waveform2flatfile.processing.windows.energy_windows], [`windows.clip_to_record`][waveform2flatfile.processing.windows.clip_to_record] |
| 7 | SNR spectra | Konno-Ohmachi smoothed Fourier amplitude ratio signal/noise per component | `snr_bandwidth` | [`filtering.snr_spectrum`][waveform2flatfile.processing.filtering.snr_spectrum] |
| 8 | Corner bounds | Lowest low cut: `lowcut_min`, raised with magnitude; highest high cut: min(`highcut_max`, `highcut_nyquist_fraction` × f<sub>Nyq</sub>) | `lowcut_min`, `magnitude_lowcut`, `highcut_max`, `highcut_nyquist_fraction` | [`chain.corner_bounds`][waveform2flatfile.processing.chain.corner_bounds], [`filtering.magnitude_lowcut`][waveform2flatfile.processing.filtering.magnitude_lowcut] |
| 9 | Corner frequencies | The band around the SNR peak where SNR ≥ `snr_threshold`, searched again above 1 Hz if both corners fall below 1 Hz | `snr_threshold` | [`filtering.corner_frequencies`][waveform2flatfile.processing.filtering.corner_frequencies] |
| 10 | Usable band | Reject if N or E has no band; drop Z and flag it if only Z has none | | [`chain.process_record`][waveform2flatfile.processing.chain.process_record] |
| 11 | Bandpass | Taper, zero-pad (Converse & Brady), Butterworth bandpass per component with its own corners, remove the padding | `filter_corners`, `acausal`, `taper_fraction` | [`filtering.bandpass`][waveform2flatfile.processing.filtering.bandpass], [`steps.padding_samples`][waveform2flatfile.processing.steps.padding_samples], [`steps.zero_pad`][waveform2flatfile.processing.steps.zero_pad], [`steps.remove_padding`][waveform2flatfile.processing.steps.remove_padding] |
| 12 | Finalise | Convert to cm/s², trim the components to the same span and length, validate | | [`prepare.finalise_im_stream`][waveform2flatfile.processing.prepare.finalise_im_stream], [`prepare.validate_im_stream`][waveform2flatfile.processing.prepare.validate_im_stream] |

## Signal-to-noise ratio

For each component the Fourier amplitude spectra of the signal window,
$|S(f)|$, and of the noise window, $|N(f)|$, are smoothed with the
Konno-Ohmachi window of bandwidth $b$ (`snr_bandwidth`):

$$
W_{KO}(f, f_c) = \left[\frac{\sin\left(b \log_{10}(f/f_c)\right)}
                        {b \log_{10}(f/f_c)}\right]^4 ,
\qquad
\mathrm{SNR}(f) = \frac{\overline{|S|}(f)}{\overline{|N|}(f)} .
$$

When the noise window is shorter than the signal window, $|N|$ is scaled by
$\sqrt{T_\mathrm{signal} / T_\mathrm{noise}}$. The SNR is evaluated at
[[`SNR_FREQUENCIES`][waveform2flatfile.processing.filtering.SNR_FREQUENCIES]][waveform2flatfile.processing.filtering.SNR_FREQUENCIES] up to the Nyquist frequency.

## Noise and signal windows

**By distance** (`snr_window = "distance"`, Altindal). With the P arrival
$t_P$ and the hypocentral distance $R_\mathrm{hypo}$, the window length is

$$
T = \min\left(\max\left(\left\lceil t_\mathrm{before}
    + \frac{R_\mathrm{hypo}}{v_{Lg}} + t_\mathrm{after} \right\rceil,
    T_\mathrm{min}\right), T_\mathrm{max}\right)
$$

and the windows are $[t_P - t_\mathrm{before} - T,\ t_P - t_\mathrm{before}]$
(noise) and $[t_P - t_\mathrm{before},\ t_P - t_\mathrm{before} + T]$
(signal); see [`DistanceWindowConfig`][waveform2flatfile.config.schema.DistanceWindowConfig].

**By energy** (`snr_window = "energy"`, Bindi). The signal window spans the
fractions `energy_range` of the cumulative squared acceleration of both
horizontals after $t_P + \Delta t$ (`arrival_shift`); the noise window has
the same length and ends at $t_P + \Delta t$; see
[`EnergyWindowConfig`][waveform2flatfile.config.schema.EnergyWindowConfig].

## Corner frequencies

The low cut is the last frequency below the SNR peak where the SNR drops
under `snr_threshold`, the high cut the first such frequency above the peak.
They are bounded by

$$
f_\mathrm{low} \ge \max(f_\mathrm{lowcut},\ f_M), \qquad
f_\mathrm{high} \le \min(f_\mathrm{highcut},\ \alpha f_\mathrm{Nyq}),
$$

where $f_\mathrm{lowcut}$ is `lowcut_min`, $f_\mathrm{highcut}$ is
`highcut_max`, $f_M$ is 0.4, 0.2, 0.1 and 0.05 Hz for $M \le 4.5$, $\le 5.5$,
$\le 6.5$ and above (when `magnitude_lowcut` is true), and $\alpha$ is
`highcut_nyquist_fraction`. The flatfile gives the corners of every
component (`lowcut_EW`, `highcut_EW`, ...) and the band where both
horizontals are usable:

$$
f_\mathrm{usable,min} = \max(f_\mathrm{low}^{EW}, f_\mathrm{low}^{NS}), \qquad
f_\mathrm{usable,max} = \min(f_\mathrm{high}^{EW}, f_\mathrm{high}^{NS}).
$$

Sd and EAS are written at every period and frequency; restrict them to the
usable band downstream (e.g. Sd only for $1/T$ inside the band).

## Modules

- [`quality`][waveform2flatfile.processing.quality]: `RecordRejected` and the checks that reject a record;
- [`steps`][waveform2flatfile.processing.steps]: detrend/taper, response removal, rotation, zero padding;
- [`windows`][waveform2flatfile.processing.windows]: the two noise/signal window methods;
- [`filtering`][waveform2flatfile.processing.filtering]: SNR spectra, corner frequencies, bandpass;
- [`chain`][waveform2flatfile.processing.chain]: `process_record`, the whole chain;
- [`prepare`][waveform2flatfile.processing.prepare]: the checks every IM input must pass, and an unfiltered
  minimal correction ([`prepare.prepare_im_stream`][waveform2flatfile.processing.prepare.prepare_im_stream]) for quick looks.

Ported from `waveform_processing/process_wf.py` (Altindal) with the
magnitude-dependent low cut and the energy windows of Bindi's
stream2segment processing. `examples/notebooks/process_one_record.py`
processes one record step by step and plots it.

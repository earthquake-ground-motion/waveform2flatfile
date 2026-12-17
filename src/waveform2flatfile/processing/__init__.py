"""Record processing: from a raw stream2segment record to filtered acceleration.

The flatfile uses `waveform2flatfile.processing.chain.process_record`, which
runs, for one 3-component record:

saturation check -> detrend, taper -> instrument response removal to
acceleration -> rotation to Z/N/E -> noise and signal windows (by distance
or by energy) -> Konno-Ohmachi smoothed SNR spectra -> corner frequencies
per component -> zero-padded acausal Butterworth bandpass -> cm/s^2.

Modules:

- `quality`: `RecordRejected` and the checks that reject a record;
- `steps`: detrend/taper, response removal, rotation, zero padding;
- `windows`: the two noise/signal window methods;
- `filtering`: SNR spectra, corner frequencies, bandpass;
- `chain`: `process_record`, the whole chain;
- `prepare`: the checks every IM input must pass, and an unfiltered
  minimal correction (`prepare_im_stream`) for quick looks.

Ported from `waveform_processing/process_wf.py` (Altindal) with the
magnitude-dependent low cut and the energy windows of Bindi's
stream2segment processing.
"""

"""Record processing: from a raw stream2segment record to filtered acceleration.

`chain.process_record` runs the whole chain for one record; the other modules
hold its steps:

- `quality`: `RecordRejected` and the checks that reject a record;
- `steps`: detrend/taper, response removal, rotation, zero padding;
- `windows`: the two noise/signal window methods;
- `filtering`: SNR spectra, corner frequencies, bandpass;
- `chain`: `process_record`, the whole chain;
- `prepare`: the checks every IM input must pass, and an unfiltered
  minimal correction (`prepare_im_stream`) for quick looks.

The Processing workflow page of the user guide has the step table, the
flowchart and the formulas. Ported from `waveform_processing/process_wf.py`
(Altindal) with the magnitude-dependent low cut and the energy windows of
Bindi's stream2segment processing.
"""

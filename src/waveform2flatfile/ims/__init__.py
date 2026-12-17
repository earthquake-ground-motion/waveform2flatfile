"""Ground motion intensity measures.

Importing this package registers the built-in measures in
`INTENSITY_MEASURES`: PGA and PGV (`peak`), EAS (`fourier`) and Sd
(`response`), all RotD50 or from both horizontals. `base.IntensityMeasure`
describes how to add one. The Intensity measures page of the user guide has
the definitions.
"""

from waveform2flatfile.ims import fourier, peak, response  # noqa: F401  (registration)
from waveform2flatfile.ims.base import INTENSITY_MEASURES, IntensityMeasure

__all__ = ["INTENSITY_MEASURES", "IntensityMeasure"]

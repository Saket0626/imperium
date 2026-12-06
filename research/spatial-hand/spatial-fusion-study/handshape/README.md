# What five proximal sensors leave unknown

We used the joint coordinates in the [Geomstats copy of SHREC’17](https://github.com/geomstats/geomstats/tree/a7433bf9c64fe211dfd8ca44f7bd3d159a246ebd/geomstats/datasets/data/hands) to ask a geometric question. If a sensor tells you the exact orientation of the first segment on every finger, how far apart could two compatible fingertip positions be? The original [SHREC’17 publication](https://doi.org/10.2312/3dor.20171049) describes how the hand skeletons were captured.

The script reads all 53 numeric rows (26 labelled Grab and 27 labelled Expand). Geomstats documents 52 and uses a table reader that consumes the first numeric row as a header. Our unit is the distance between index and little knuckles on that same hand, which avoids converting source coordinates into guessed millimetres. Every row is a static pose. This analysis estimates neither latency nor true touch.

For the four non-thumb digits, hold the first two bones fixed. Turn only the last bone toward or away from the palm by 25° around a perpendicular hinge. Hold the palm and other digits still. The two configurations produce identical ideal static orientations on every proximal module, even with perfect camera calibration before occlusion. A distal bone of length L then moves its fingertip by 2 L sin(12.5°). An estimate from the identical observations has at least half this error on one of the configurations. This is a kinematic ambiguity, conditional on that excursion being available. It is not a measured new gesture from the dataset.

For the index, the median separation is **12.36% of knuckle span**. For a 60 mm index-to-little knuckle span used as an example, that is 7.4 mm of fingertip ambiguity, or at least 3.7 mm error for one of the paired configurations. The 60 mm span is illustrative and differs from overall hand width measured across the skin. A camera view of the fingertip, a distal bend sensor, or a contact signal can supply information that another proximal gyro cannot.

The JSON also reports the error of a simple straight-finger baseline using true segment lengths and the measured proximal orientation. It illustrates the range of poses; it does not represent a calibrated hand model. Thumb anatomy differs, so the single-hinge calculation excludes the thumb.

Run `python handshape.py`. It retrieves only the two pinned files, records their SHA-256 identities and writes [results.json](results.json).

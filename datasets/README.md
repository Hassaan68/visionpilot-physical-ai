# VisionPilot Datasets & Calibration Targets

This directory contains reproducible target generation scripts for optical sharpness, exposure, and relative multi-camera consistency evaluation.

## Important Scientific Caveat

- **Synthetic / Home-Printed Targets Are NOT Certified Colour References**: Printing `visionpilot_synthetic_target.png` on a consumer printer produces uncharacterized pigments under uncalibrated ambient illumination. VisionPilot explicitly sets `"is_certified_reference": false` in generated patch metadata and flags any CIEDE2000 calculation against uncertified targets with a warning.
- **Relative Consistency vs. Absolute Calibration**: Multi-device comparison (`compare_device_images`) evaluates *relative* luminance and CIE $L^*a^*b^*$ consistency across cameras observing the same scene—not absolute colorimetric calibration.
- **Certified Calibration**: For certified absolute CIEDE2000 colour evaluation, supply measured spectrophotometer $L^*a^*b^*$ patch values from a certified target (e.g., X-Rite / Calibrite ColorChecker Classic) under controlled D65/D50 illumination and explicitly mark `"is_certified_reference": true`.

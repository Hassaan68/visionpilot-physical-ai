# Computer Vision & Image Quality Metrics

VisionPilot uses deterministic, transparent computer vision metrics computed with OpenCV, NumPy, SciPy, and scikit-image. The LLM agent never invents or estimates image quality metrics; every numeric score originates from `ImageQualityAnalyzer`.

## Metrics, Use Cases, and Limitations

| Metric | Computation | Suitable Use Cases | Limitations |
| :--- | :--- | :--- | :--- |
| **Sharpness (Laplacian Variance)** | $\mathrm{Var}(\nabla^2 Y)$ via 3x3 OpenCV Laplacian on Rec.709 luminance $Y$ | Relative focus comparison on the same scene; detecting defocus blur | Scene-dependent: flat/low-texture scenes produce low values even when in focus; high sensor noise inflates variance |
| **Tenengrad Energy** | Mean squared Sobel gradient magnitude $(G_x^2 + G_y^2)$ | Edge-strength monitoring alongside Laplacian variance | Sensitive to image scale, illumination contrast, and noise |
| **FFT High-Frequency Ratio** | Fraction of 2D FFT spectral power outside inner 25% radius | Complementary blur indicator less sensitive to single isolated edges | High-frequency noise increases ratio; periodic textures skew distribution |
| **Brightness & Exposure Distribution** | Rec.709 luminance mean, median, P5, P95, skewness | Closed-loop exposure compensation control and dynamic range inspection | Mean luminance assumes balanced reflectance; intentionally dark/bright scenes require task-specific thresholds |
| **Highlight & Shadow Clipping** | % of pixels with $Y \ge 250$ (highlights) or $Y \le 5$ (shadows) | Detecting saturated highlights and crushed shadows | Does not recover raw sensor clipping prior to camera ISP tone-mapping |
| **Contrast (RMS & P95-P5)** | Standard deviation $\sigma_Y$ and 90% inter-percentile spread | Detecting haze, glare, or flat low-contrast captures | Bimodal scenes can report high RMS contrast despite clipped details |
| **Noise Estimate (Immerkaer)** | Immerkaer (1996) 3x3 high-pass mask absolute residual estimator | Monitoring ISO amplification noise in low-light scenes | Fine repetitive textures (e.g., dense fabric or text) can slightly bias the estimate upward |
| **Cross-Device Colour Consistency** | Pairwise CIEDE2000 on mean CIE $L^*a^*b^*$ + RGB white-balance ratio differences | Comparing relative exposure and colour alignment across multiple smartphones observing the same scene | **Relative metric only**; assumes standard sRGB decoding without ICC camera profiles and does **not** represent absolute colorimetric calibration |
| **Reference CIEDE2000** | `skimage.color.deltaE_ciede2000` over explicitly provided normalized ROIs vs reference $L^*a^*b^*$ values | Quantitative colour delta checks when a reference chart is present | **Never computed without explicit reference patches.** Home-printed charts must set `is_certified_reference=false` and produce an explicit uncertified warning |

## Full-Reference Metric Policy

VisionPilot strictly refuses to compute full-reference metrics (e.g., reference CIEDE2000) unless valid reference data is explicitly provided in `QualityObjective.reference_patches`. When no reference is supplied, reference metric fields remain `null`.

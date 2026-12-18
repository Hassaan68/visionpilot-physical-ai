"""Deterministic computer vision image quality and cross-device consistency engine."""

from __future__ import annotations

import math
from itertools import combinations
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray
from scipy.stats import skew
from skimage.color import deltaE_ciede2000, rgb2lab

from visionpilot_backend.domain.models import (
    CaptureRecord,
    CrossDeviceComparison,
    CrossDevicePairComparison,
    ImageQualityMetrics,
    QualityObjective,
    ReferenceColorPatch,
)

# Immerkaer (1996) 3x3 fast noise estimation convolution kernel
_IMMERKAER_KERNEL = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float64)


class ImageQualityAnalyzer:
    """Computes deterministic, verifiable image quality metrics using OpenCV/NumPy/SciPy/skimage."""

    @staticmethod
    def load_bgr(path: str | Path) -> NDArray[np.uint8]:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Failed to decode image file: {path}")
        return img.astype(np.uint8)

    @staticmethod
    def decode_bgr(raw_bytes: bytes) -> NDArray[np.uint8]:
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Failed to decode image bytes")
        return img.astype(np.uint8)

    @staticmethod
    def compute_sharpness_laplacian(gray: NDArray[np.float64]) -> float:
        lap = np.asarray(cv2.Laplacian(gray, cv2.CV_64F), dtype=np.float64)
        return float(np.var(lap))

    @staticmethod
    def compute_tenengrad(gray: NDArray[np.float64]) -> float:
        gx = np.asarray(cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3), dtype=np.float64)
        gy = np.asarray(cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3), dtype=np.float64)
        return float(np.mean(gx * gx + gy * gy))

    @staticmethod
    def compute_fft_high_freq_ratio(gray: NDArray[np.float64]) -> float:
        h, w = gray.shape
        if h < 16 or w < 16:
            return 0.0
        # Downsample very large frames deterministically for bounded FFT compute
        if max(h, w) > 512:
            scale = 512.0 / max(h, w)
            gray_small = np.asarray(
                cv2.resize(
                    gray,
                    (max(16, int(w * scale)), max(16, int(h * scale))),
                    interpolation=cv2.INTER_AREA,
                ),
                dtype=np.float64,
            )
        else:
            gray_small = gray
        centered = gray_small - float(np.mean(gray_small))
        fft_mag = np.abs(np.fft.fftshift(np.fft.fft2(centered)))
        power = fft_mag * fft_mag
        total_power = float(np.sum(power))
        if total_power <= 1e-12:
            return 0.0
        cy, cx = gray_small.shape[0] // 2, gray_small.shape[1] // 2
        yy, xx = np.ogrid[: gray_small.shape[0], : gray_small.shape[1]]
        radius = min(cy, cx) * 0.25
        low_mask = ((yy - cy) ** 2 + (xx - cx) ** 2) <= (radius * radius)
        high_power = float(np.sum(power[~low_mask]))
        return float(high_power / total_power)

    @staticmethod
    def compute_noise_immerkaer(gray: NDArray[np.float64]) -> float:
        """Immerkaer (1996) fast additive Gaussian noise sigma estimator."""
        h, w = gray.shape
        if h < 5 or w < 5:
            return 0.0
        response = cv2.filter2D(gray, cv2.CV_64F, _IMMERKAER_KERNEL)
        # Exclude 1px border artifacts
        interior = response[1:-1, 1:-1]
        sigma = float(np.sum(np.abs(interior))) * math.sqrt(0.5 * math.pi) / (
            6.0 * (w - 2) * (h - 2)
        )
        return max(0.0, sigma)

    @staticmethod
    def _evaluate_reference_patches(
        rgb_float: NDArray[np.float64],
        patches: list[ReferenceColorPatch],
    ) -> tuple[float, float, dict[str, float], bool, str | None]:
        h, w, _ = rgb_float.shape
        lab_img = rgb2lab(rgb_float)
        patch_errors: dict[str, float] = {}
        all_certified = True

        for patch in patches:
            if not patch.is_certified_reference:
                all_certified = False
            x0 = max(0, min(w - 1, int(round(patch.roi_x_norm * w))))
            y0 = max(0, min(h - 1, int(round(patch.roi_y_norm * h))))
            x1 = max(x0 + 1, min(w, int(round((patch.roi_x_norm + patch.roi_w_norm) * w))))
            y1 = max(y0 + 1, min(h, int(round((patch.roi_y_norm + patch.roi_h_norm) * h))))
            roi = lab_img[y0:y1, x0:x1]
            measured_lab = np.mean(roi.reshape(-1, 3), axis=0)
            ref_lab = np.array(
                [patch.reference_l, patch.reference_a, patch.reference_b], dtype=np.float64
            )
            de = float(deltaE_ciede2000(measured_lab.reshape(1, 1, 3), ref_lab.reshape(1, 1, 3))[0, 0])
            patch_errors[patch.patch_name] = round(de, 4)

        values = list(patch_errors.values())
        mean_de = round(float(np.mean(values)), 4)
        max_de = round(float(np.max(values)), 4)
        warning: str | None = None
        if not all_certified:
            warning = (
                "Reference patches include uncertified target data (e.g., home-printed or "
                "synthetic chart). CIEDE2000 values are indicative only and do not represent "
                "certified absolute colorimetric calibration."
            )
        return mean_de, max_de, patch_errors, all_certified, warning

    def evaluate_bgr(
        self,
        bgr: NDArray[np.uint8],
        *,
        capture_id: str,
        device_id: str,
        is_simulated: bool,
        objective: QualityObjective,
    ) -> ImageQualityMetrics:
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        rgb_float = rgb.astype(np.float64) / 255.0

        # Rec.709 luminance in [0, 255]
        gray = (
            0.2126 * rgb[:, :, 0].astype(np.float64)
            + 0.7152 * rgb[:, :, 1].astype(np.float64)
            + 0.0722 * rgb[:, :, 2].astype(np.float64)
        )

        sharpness_lap = self.compute_sharpness_laplacian(gray)
        tenengrad = self.compute_tenengrad(gray)
        fft_hf = self.compute_fft_high_freq_ratio(gray)

        brightness_mean = float(np.mean(gray))
        brightness_median = float(np.median(gray))
        brightness_p5 = float(np.percentile(gray, 5))
        brightness_p95 = float(np.percentile(gray, 95))
        flat_gray = gray.ravel()
        hist_skew = (
            float(skew(flat_gray)) if float(np.std(flat_gray)) > 1e-6 else 0.0
        )

        highlight_clip_pct = float(np.mean(gray >= 250.0) * 100.0)
        shadow_clip_pct = float(np.mean(gray <= 5.0) * 100.0)
        contrast_rms = float(np.std(gray))
        dynamic_range = float(brightness_p95 - brightness_p5)
        noise_est = self.compute_noise_immerkaer(gray)

        mean_r, mean_g, mean_b = (
            float(np.mean(rgb_float[:, :, 0]) * 255.0),
            float(np.mean(rgb_float[:, :, 1]) * 255.0),
            float(np.mean(rgb_float[:, :, 2]) * 255.0),
        )
        lab_pixel = rgb2lab(
            np.array([[[mean_r / 255.0, mean_g / 255.0, mean_b / 255.0]]], dtype=np.float64)
        )[0, 0]
        mean_lab = (float(lab_pixel[0]), float(lab_pixel[1]), float(lab_pixel[2]))

        # Reference CIEDE2000 ONLY when explicit ReferenceColorPatch definitions are supplied
        ref_mean: float | None = None
        ref_max: float | None = None
        ref_errors: dict[str, float] | None = None
        ref_certified: bool | None = None
        ref_warning: str | None = None
        if objective.reference_patches:
            (
                ref_mean,
                ref_max,
                ref_errors,
                ref_certified,
                ref_warning,
            ) = self._evaluate_reference_patches(rgb_float, objective.reference_patches)

        thresholds = objective.thresholds
        is_blurry = sharpness_lap < thresholds.min_sharpness_laplacian

        failing: list[str] = []
        if is_blurry:
            failing.append(
                f"blurry_or_low_sharpness ({sharpness_lap:.1f} < {thresholds.min_sharpness_laplacian:.1f})"
            )
        if brightness_mean < thresholds.target_brightness_min:
            failing.append(
                f"underexposed ({brightness_mean:.1f} < {thresholds.target_brightness_min:.1f})"
            )
        if brightness_mean > thresholds.target_brightness_max:
            failing.append(
                f"overexposed ({brightness_mean:.1f} > {thresholds.target_brightness_max:.1f})"
            )
        if highlight_clip_pct > thresholds.max_highlight_clipping_pct:
            failing.append(
                f"highlight_clipping ({highlight_clip_pct:.2f}% > {thresholds.max_highlight_clipping_pct:.2f}%)"
            )
        if shadow_clip_pct > thresholds.max_shadow_clipping_pct:
            failing.append(
                f"shadow_clipping ({shadow_clip_pct:.2f}% > {thresholds.max_shadow_clipping_pct:.2f}%)"
            )
        if contrast_rms < thresholds.min_contrast_rms:
            failing.append(
                f"low_contrast ({contrast_rms:.1f} < {thresholds.min_contrast_rms:.1f})"
            )
        if noise_est > thresholds.max_noise_estimate:
            failing.append(
                f"excessive_noise ({noise_est:.2f} > {thresholds.max_noise_estimate:.2f})"
            )
        if (
            ref_mean is not None
            and thresholds.max_reference_ciede2000 is not None
            and ref_mean > thresholds.max_reference_ciede2000
        ):
            failing.append(
                f"reference_ciede2000_exceeded ({ref_mean:.2f} > {thresholds.max_reference_ciede2000:.2f})"
            )

        return ImageQualityMetrics(
            capture_id=capture_id,
            device_id=device_id,
            is_simulated=is_simulated,
            width=w,
            height=h,
            sharpness_laplacian_var=round(sharpness_lap, 3),
            tenengrad_energy=round(tenengrad, 3),
            fft_high_freq_ratio=round(fft_hf, 5),
            is_blurry=is_blurry,
            brightness_mean=round(brightness_mean, 3),
            brightness_median=round(brightness_median, 3),
            brightness_p5=round(brightness_p5, 3),
            brightness_p95=round(brightness_p95, 3),
            histogram_skewness=round(hist_skew, 4),
            highlight_clipping_pct=round(highlight_clip_pct, 3),
            shadow_clipping_pct=round(shadow_clip_pct, 3),
            contrast_rms=round(contrast_rms, 3),
            dynamic_range_p95_p5=round(dynamic_range, 3),
            noise_estimate_immerkaer=round(noise_est, 4),
            mean_rgb=(round(mean_r, 3), round(mean_g, 3), round(mean_b, 3)),
            mean_lab=(round(mean_lab[0], 3), round(mean_lab[1], 3), round(mean_lab[2], 3)),
            reference_ciede2000_mean=ref_mean,
            reference_ciede2000_max=ref_max,
            reference_patch_errors=ref_errors,
            reference_is_certified=ref_certified,
            reference_warning=ref_warning,
            meets_objective=len(failing) == 0,
            failing_criteria=failing,
        )

    def evaluate_capture(
        self, capture: CaptureRecord, objective: QualityObjective
    ) -> ImageQualityMetrics:
        bgr = self.load_bgr(capture.file_path)
        return self.evaluate_bgr(
            bgr,
            capture_id=capture.capture_id,
            device_id=capture.device_id,
            is_simulated=capture.is_simulated,
            objective=objective,
        )

    def compare_captures(
        self,
        captures: list[CaptureRecord],
        *,
        objective: QualityObjective,
    ) -> CrossDeviceComparison:
        """Measure relative colour, brightness, and sharpness consistency across devices."""
        if len(captures) < 2:
            raise ValueError("compare_captures requires at least 2 captures")

        metrics_by_cap: dict[str, ImageQualityMetrics] = {}
        for cap in captures:
            if cap.quality_metrics is not None:
                metrics_by_cap[cap.capture_id] = cap.quality_metrics
            else:
                metrics_by_cap[cap.capture_id] = self.evaluate_capture(cap, objective)

        pairs: list[CrossDevicePairComparison] = []
        delta_es: list[float] = []
        brightness_diffs: list[float] = []

        for cap_a, cap_b in combinations(captures, 2):
            ma = metrics_by_cap[cap_a.capture_id]
            mb = metrics_by_cap[cap_b.capture_id]

            lab_a = np.array([[ma.mean_lab]], dtype=np.float64)
            lab_b = np.array([[mb.mean_lab]], dtype=np.float64)
            de = float(deltaE_ciede2000(lab_a, lab_b)[0, 0])
            b_diff = abs(ma.brightness_mean - mb.brightness_mean)
            c_diff = abs(ma.contrast_rms - mb.contrast_rms)
            sharp_ratio = max(ma.sharpness_laplacian_var, 1e-6) / max(
                mb.sharpness_laplacian_var, 1e-6
            )

            # White balance channel ratios (R/G, B/G, R/B)
            def _wb_ratios(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
                r, g, b = max(rgb[0], 1e-3), max(rgb[1], 1e-3), max(rgb[2], 1e-3)
                return (r / g, b / g, r / b)

            wb_a = _wb_ratios(ma.mean_rgb)
            wb_b = _wb_ratios(mb.mean_rgb)
            wb_diff = (
                round(abs(wb_a[0] - wb_b[0]), 4),
                round(abs(wb_a[1] - wb_b[1]), 4),
                round(abs(wb_a[2] - wb_b[2]), 4),
            )

            delta_es.append(de)
            brightness_diffs.append(b_diff)
            pairs.append(
                CrossDevicePairComparison(
                    device_a=cap_a.device_id,
                    device_b=cap_b.device_id,
                    capture_a=cap_a.capture_id,
                    capture_b=cap_b.capture_id,
                    mean_delta_e_ciede2000=round(de, 4),
                    brightness_diff=round(b_diff, 3),
                    contrast_diff=round(c_diff, 3),
                    sharpness_ratio=round(sharp_ratio, 4),
                    wb_rgb_ratio_diff=wb_diff,
                )
            )

        max_de = round(max(delta_es), 4)
        mean_de = round(float(np.mean(delta_es)), 4)
        max_b = round(max(brightness_diffs), 3)
        threshold = objective.thresholds.max_cross_device_delta_e
        within_threshold = None if threshold is None else (max_de <= threshold)

        return CrossDeviceComparison(
            is_simulated=any(c.is_simulated for c in captures),
            device_ids=[c.device_id for c in captures],
            capture_ids=[c.capture_id for c in captures],
            pairs=pairs,
            max_delta_e_ciede2000=max_de,
            mean_delta_e_ciede2000=mean_de,
            max_brightness_spread=max_b,
            within_threshold=within_threshold,
            threshold_delta_e=threshold,
        )

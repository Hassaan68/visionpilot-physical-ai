"""Generate printable/digital synthetic calibration charts for local experiments.

IMPORTANT:
A home-printed version of this chart is NOT a certified colour reference.
Use it only for sharpness, exposure, framing, and *relative* cross-device
consistency experiments unless measured with a calibrated spectrophotometer.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from skimage.color import rgb2lab

from visionpilot_backend.simulator.camera import render_base_calibration_chart


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "generated"
    out_dir.mkdir(parents=True, exist_ok=True)
    chart_bgr = render_base_calibration_chart(1280, 960)
    img_path = out_dir / "visionpilot_synthetic_target.png"
    cv2.imwrite(str(img_path), chart_bgr)

    # Compute exact sRGB -> CIE Lab values of the digital synthetic patches (uncertified)
    rgb = cv2.cvtColor(chart_bgr, cv2.COLOR_BGR2RGB).astype(np.float64) / 255.0
    patches = []
    # Matches the 6 colour patch rectangles in render_base_calibration_chart scaled to 1280x960
    h, w, _ = rgb.shape
    patch_w = 84
    patch_h = 70
    for i in range(6):
        x0_norm = (36 + i * (patch_w + 12)) / 640.0
        y0_norm = 300 / 480.0
        w_norm = patch_w / 640.0
        h_norm = patch_h / 480.0
        x0, y0 = int(x0_norm * w), int(y0_norm * h)
        x1, y1 = int((x0_norm + w_norm) * w), int((y0_norm + h_norm) * h)
        roi = rgb[y0 + 6 : y1 - 6, x0 + 6 : x1 - 6]
        lab = np.mean(rgb2lab(roi).reshape(-1, 3), axis=0)
        patches.append(
            {
                "patch_name": f"synthetic_patch_{i + 1}",
                "roi_x_norm": round(x0_norm, 4),
                "roi_y_norm": round(y0_norm, 4),
                "roi_w_norm": round(w_norm, 4),
                "roi_h_norm": round(h_norm, 4),
                "reference_l": round(float(lab[0]), 3),
                "reference_a": round(float(lab[1]), 3),
                "reference_b": round(float(lab[2]), 3),
                "is_certified_reference": False,
                "reference_source_note": (
                    "Digital synthetic patch value (uncertified). Do NOT treat a "
                    "home-printed chart as a certified colorimetric reference."
                ),
            }
        )

    meta_path = out_dir / "visionpilot_synthetic_target_patches.json"
    meta_path.write_text(json.dumps({"patches": patches}, indent=2), encoding="utf-8")
    print(f"Generated {img_path} and {meta_path}")


if __name__ == "__main__":
    main()

"""Rooftop sizing — honest port of the original ``ai/rooftop_analysis.py``.

Original behaviour (see ../../ORIGINAL_VS_REBUILT.md): roof area was
``(height * width) / 100`` "sqm" — i.e. a function of image resolution,
not of the roof — "solar efficiency" was mean image brightness, panel
count was ``max(4, area / 300)``, savings ``panels * 12000`` and
feasibility was always ``"High"``.

What a photo alone can and cannot tell you:

* Without a scale reference (known roof dimensions, metres-per-pixel
  from drone altitude/GSD, a measured object in frame) **no** area in
  m² can be derived from pixels. This module therefore never invents
  one: image statistics are reported as image statistics, and sizing
  is computed only when the caller supplies ``roof_area_sqm``.
* With a supplied area, sizing is transparent arithmetic:
  ``usable = area x usable_fraction``,
  ``panels = floor(usable / panel_area_sqm)``,
  ``capacity_kwp = panels x watts_per_panel / 1000``, and generation
  comes from :mod:`app.estimator` (stated formula + assumptions),
  not a hidden constant.
* ``panel_like_pixel_fraction`` is a crude colour heuristic (dark,
  blue-dominant pixels, typical of PV glass in daylight photos). It
  is labelled as such, is **not** panel detection, and carries no
  accuracy claim. Real localisation would need a model trained on
  labelled rooftop imagery — the original's COCO-pretrained
  ``yolov8n.pt`` has no solar-panel class (see ORIGINAL_VS_REBUILT.md).

The upload is processed in memory and not persisted (the original
saved every upload to ``backend/uploads/`` forever; 37 were committed
to git).
"""

from __future__ import annotations

import io
import math

from .estimator import estimate_generation


def analyze_rooftop(
    image_bytes: bytes,
    roof_area_sqm: float | None = None,
    usable_fraction: float = 0.70,
    panel_area_sqm: float = 2.0,
    watts_per_panel: float = 550.0,
    peak_sun_hours: float = 5.2,
    performance_ratio: float = 0.80,
    tariff_per_kwh: float | None = None,
) -> dict:
    """Image statistics + (only with a supplied area) panel sizing.

    Raises ``ValueError`` for undecodable images or impossible inputs;
    the API layer maps that to HTTP 422.
    """
    import numpy as np
    from PIL import Image

    if roof_area_sqm is not None and roof_area_sqm <= 0:
        raise ValueError("roof_area_sqm must be positive")
    if not 0 < usable_fraction <= 1:
        raise ValueError("usable_fraction must be in (0, 1]")
    if panel_area_sqm <= 0 or watts_per_panel <= 0:
        raise ValueError("panel_area_sqm and watts_per_panel must be positive")

    try:
        image = Image.open(io.BytesIO(image_bytes))
        image.load()
        rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    except Exception as exc:
        raise ValueError("could not decode image; send a JPEG or PNG") from exc

    height, width = int(rgb.shape[0]), int(rgb.shape[1])
    brightness = float(rgb.mean() / 255.0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    # Dark and blue-dominant: PV-glass-like. Heuristic only (see docstring).
    panel_like = float(((b > r + 10) & (b >= g) & (rgb.mean(axis=2) < 140)).mean())

    result: dict = {
        "mode": "heuristic-image-stats+transparent-sizing",
        "image": {
            "width_px": width,
            "height_px": height,
            "mean_brightness_0_1": round(brightness, 4),
            "panel_like_pixel_fraction": round(panel_like, 4),
            "panel_like_note": (
                "Fraction of dark, blue-dominant pixels (PV-glass-like "
                "colour heuristic). Not panel detection; no accuracy claim."
            ),
        },
        "inputs": {
            "roof_area_sqm": roof_area_sqm,
            "usable_fraction": usable_fraction,
            "panel_area_sqm": panel_area_sqm,
            "watts_per_panel": watts_per_panel,
            "peak_sun_hours": peak_sun_hours,
            "performance_ratio": performance_ratio,
            "tariff_per_kwh": tariff_per_kwh,
        },
        "sizing": None,
        "generation_estimate": None,
        "assumptions": [
            "Usable fraction accounts for setbacks, walkways, shading "
            "obstructions and tilt spacing; it is an input, not measured "
            "from the photo.",
            "No structural, shading, orientation or grid-connection "
            "assessment is performed — feasibility needs a site survey.",
        ],
    }

    if roof_area_sqm is None:
        result["sizing_note"] = (
            "No roof_area_sqm supplied: panel count and capacity cannot "
            "be derived from pixels without a scale reference, so none "
            "is reported. Supply the measured roof area (m²) to size a "
            "system."
        )
        return result

    usable = roof_area_sqm * usable_fraction
    panels = math.floor(usable / panel_area_sqm)
    capacity_kwp = panels * watts_per_panel / 1000.0
    result["sizing"] = {
        "roof_area_sqm": roof_area_sqm,
        "usable_area_sqm": round(usable, 2),
        "recommended_panels": panels,
        "capacity_kwp": round(capacity_kwp, 3),
        "formula": (
            "panels = floor(roof_area_sqm x usable_fraction / "
            "panel_area_sqm); capacity_kwp = panels x watts_per_panel / 1000"
        ),
    }
    if panels > 0:
        result["generation_estimate"] = estimate_generation(
            capacity_kwp=capacity_kwp,
            peak_sun_hours=peak_sun_hours,
            performance_ratio=performance_ratio,
            days=365,
            tariff_per_kwh=tariff_per_kwh,
        )
    else:
        result["sizing_note"] = (
            "Usable area fits zero panels at the given panel size."
        )
    return result

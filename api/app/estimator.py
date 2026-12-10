"""Transparent solar generation estimation.

Formula (stated in every response, no hidden model):
    daily_kwh = capacity_kwp x peak_sun_hours x performance_ratio

Capacity can be given directly or as panel_count x watts_per_panel.
All inputs are validated by pydantic ranges in main.py; assumptions
(performance ratio, CO2 factor, tariff) are inputs with stated defaults,
never silently baked-in "facts".
"""

from __future__ import annotations


def estimate_generation(
    capacity_kwp: float,
    peak_sun_hours: float,
    performance_ratio: float = 0.80,
    days: int = 30,
    tariff_per_kwh: float | None = None,
    co2_kg_per_kwh: float = 0.82,
) -> dict:
    daily = capacity_kwp * peak_sun_hours * performance_ratio
    period = daily * days
    annual = daily * 365
    result = {
        "inputs": {
            "capacity_kwp": capacity_kwp,
            "peak_sun_hours_per_day": peak_sun_hours,
            "performance_ratio": performance_ratio,
            "days": days,
            "tariff_per_kwh": tariff_per_kwh,
            "co2_kg_per_kwh": co2_kg_per_kwh,
        },
        "formula": "daily_kwh = capacity_kwp x peak_sun_hours x performance_ratio",
        "daily_kwh": round(daily, 3),
        "period_kwh": round(period, 2),
        "annual_kwh": round(annual, 2),
        "specific_yield_kwh_per_kwp_day": round(daily / capacity_kwp, 3),
        "co2_avoided_kg_period": round(period * co2_kg_per_kwh, 2),
        "assumptions": [
            "Peak sun hours and performance ratio are user inputs; the "
            "estimate is only as good as those inputs [KB-GENERATION-006].",
            "Performance ratio bundles inverter, temperature, wiring, "
            "soiling and mismatch losses (healthy rooftop: ~0.70-0.85).",
            "No shading, degradation, downtime or clipping is modelled.",
            f"CO2 factor {co2_kg_per_kwh} kg/kWh is an editable planning "
            "assumption, not a measured grid value.",
        ],
    }
    if tariff_per_kwh is not None:
        result["savings_period"] = round(period * tariff_per_kwh, 2)
        result["savings_annual"] = round(annual * tariff_per_kwh, 2)
    return result


def hourly_generation_profile(
    capacity_kwp: float,
    peak_sun_hours: float,
    performance_ratio: float = 0.80,
    sunrise_hour: float = 6.0,
    sunset_hour: float = 18.0,
) -> dict:
    """Chart-ready hourly generation curve for one day.

    Port of the original frontend ``EnergyChart`` idea — except the
    original plotted five hardcoded monthly numbers. This profile is
    derived from the same transparent daily formula as
    :func:`estimate_generation`: a sinusoidal daylight bell between
    sunrise and sunset, normalised so the 24 hourly values sum to
    ``daily_kwh`` exactly (before rounding). It is a *shape* model for
    visualisation/planning, not a forecast: real output follows actual
    irradiance, panel orientation/tilt and weather (see
    ``app/weather.py`` for a same-day peak-sun-hours forecast).
    """
    import math

    if not 0 <= sunrise_hour < sunset_hour <= 24:
        raise ValueError("require 0 <= sunrise_hour < sunset_hour <= 24")
    daily = capacity_kwp * peak_sun_hours * performance_ratio
    daylight = sunset_hour - sunrise_hour

    weights = []
    for hour in range(24):
        mid = hour + 0.5  # sample the bell at the middle of each hour
        if sunrise_hour <= mid <= sunset_hour:
            weights.append(math.sin(math.pi * (mid - sunrise_hour) / daylight))
        else:
            weights.append(0.0)
    total_weight = sum(weights)

    series = []
    for hour, weight in enumerate(weights):
        kwh = daily * weight / total_weight if total_weight else 0.0
        series.append({
            "hour": hour,
            "label": f"{hour:02d}:00",
            "kwh": round(kwh, 4),
            "avg_kw": round(kwh, 4),  # kWh over one hour == mean kW
        })
    peak = max(series, key=lambda point: point["kwh"])
    return {
        "inputs": {
            "capacity_kwp": capacity_kwp,
            "peak_sun_hours_per_day": peak_sun_hours,
            "performance_ratio": performance_ratio,
            "sunrise_hour": sunrise_hour,
            "sunset_hour": sunset_hour,
        },
        "formula": (
            "daily_kwh = capacity_kwp x peak_sun_hours x "
            "performance_ratio, distributed over daylight hours as a "
            "sinusoidal bell normalised to sum to daily_kwh"
        ),
        "daily_kwh": round(daily, 3),
        "peak_hour": peak["hour"],
        "peak_avg_kw": peak["avg_kw"],
        "series": series,
        "assumptions": [
            "Sinusoidal daylight shape between the given sunrise/sunset; "
            "no clouds, shading, orientation or temperature effects.",
            "Hourly values sum to daily_kwh (before rounding) by "
            "construction — this is a planning/visualisation profile, "
            "not a weather forecast.",
        ],
    }

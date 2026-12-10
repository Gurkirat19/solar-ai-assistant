"""Weather + solar outlook — port of the original ``ai/weather.py``.

Original: OpenWeatherMap with ``API_KEY = "YOUR_API_KEY"`` placeholder,
imported in ``app.py`` but never called, no timeout and no error
handling (any failure was a ``KeyError`` -> HTTP 500).

Port: Open-Meteo (https://open-meteo.com), which needs **no API key**:

* city -> coordinates via the Open-Meteo geocoding API (the original
  took a city name), or callers may pass latitude/longitude directly;
* current conditions + today's hourly shortwave radiation from the
  forecast API, summarised as a peak-sun-hours estimate for today
  (sum of hourly radiation / 1000 — radiation is in W/m² averaged
  over each hour, so the sum is Wh/m²; 1 peak sun hour = 1 kWh/m²).

That peak-sun-hours figure plugs straight into
``POST /api/estimate`` / ``/api/estimate/hourly``. It is a forecast
from a weather model, labelled as such — not a measurement.

Network access goes through an injectable ``fetcher(url, params) ->
dict`` so tests never touch the network. The default fetcher uses
httpx with a 5 s timeout; failures raise :class:`WeatherUnavailable`
(API layer: HTTP 502) and an unknown city raises ``ValueError``
(HTTP 422) instead of crashing.
"""

from __future__ import annotations

from typing import Callable

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

Fetcher = Callable[[str, dict], dict]

# WMO weather codes (Open-Meteo `weather_code`) -> short label.
_WMO = {
    0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle",
    55: "dense drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 80: "light showers",
    81: "showers", 82: "violent showers", 95: "thunderstorm",
    96: "thunderstorm with hail", 99: "thunderstorm with hail",
}


class WeatherUnavailable(RuntimeError):
    """Upstream weather service unreachable / returned garbage."""


def _default_fetcher(url: str, params: dict) -> dict:
    import httpx

    try:
        response = httpx.get(url, params=params, timeout=5.0)
        response.raise_for_status()
        return response.json()
    except Exception as exc:  # network, HTTP status, bad JSON
        raise WeatherUnavailable(f"weather service unavailable: {exc}") from exc


def geocode_city(city: str, fetcher: Fetcher | None = None) -> dict:
    """Resolve a city name to {name, country, latitude, longitude}."""
    fetch = fetcher or _default_fetcher
    data = fetch(GEOCODING_URL, {"name": city, "count": 1, "language": "en",
                                  "format": "json"})
    results = data.get("results") or []
    if not results:
        raise ValueError(f"city not found: {city!r}")
    top = results[0]
    return {
        "name": top.get("name", city),
        "country": top.get("country"),
        "latitude": float(top["latitude"]),
        "longitude": float(top["longitude"]),
    }


def fetch_weather(
    latitude: float,
    longitude: float,
    fetcher: Fetcher | None = None,
    place: dict | None = None,
) -> dict:
    """Current conditions + today's forecast peak sun hours."""
    fetch = fetcher or _default_fetcher
    data = fetch(FORECAST_URL, {
        "latitude": latitude,
        "longitude": longitude,
        "current": ("temperature_2m,relative_humidity_2m,cloud_cover,"
                    "weather_code,wind_speed_10m"),
        "hourly": "shortwave_radiation",
        "forecast_days": 1,
        "timezone": "auto",
    })
    current = data.get("current") or {}
    if "temperature_2m" not in current:
        raise WeatherUnavailable("weather service returned no current conditions")

    radiation = [v for v in (data.get("hourly") or {}).get(
        "shortwave_radiation", []) if isinstance(v, (int, float))]
    # W/m² hourly means -> Wh/m² for the day -> peak sun hours.
    peak_sun_hours_today = round(sum(radiation) / 1000.0, 2) if radiation else None
    cloud = current.get("cloud_cover")
    if cloud is None:
        outlook = "unknown (no cloud-cover data)"
    elif cloud < 25:
        outlook = "good solar generation expected (low cloud cover)"
    elif cloud < 60:
        outlook = "moderate solar generation expected (partial cloud cover)"
    else:
        outlook = "reduced solar generation expected (heavy cloud cover)"

    return {
        "source": "Open-Meteo (keyless forecast API)",
        "place": place or {"latitude": latitude, "longitude": longitude},
        "observed_at": current.get("time"),
        "temperature_c": current.get("temperature_2m"),
        "humidity_percent": current.get("relative_humidity_2m"),
        "cloud_cover_percent": cloud,
        "wind_speed_kmh": current.get("wind_speed_10m"),
        "condition": _WMO.get(current.get("weather_code"),
                              f"weather_code {current.get('weather_code')}"),
        "forecast_peak_sun_hours_today": peak_sun_hours_today,
        "solar_outlook": outlook,
        "note": (
            "Forecast values from a weather model, not measurements. "
            "forecast_peak_sun_hours_today can be passed as "
            "peak_sun_hours to /api/estimate for a same-day estimate."
        ),
    }


def weather_for_city(city: str, fetcher: Fetcher | None = None) -> dict:
    """Original ``get_weather(city)`` signature, working implementation."""
    place = geocode_city(city, fetcher=fetcher)
    return fetch_weather(place["latitude"], place["longitude"],
                         fetcher=fetcher, place=place)

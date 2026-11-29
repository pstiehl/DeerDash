"""Pin Oak weather: current conditions, rain over the last days and the forecast.

Writes site/weather.json. The camp location comes from the club cameras' GPS at run time
(via the Reveal login) and is never written anywhere: only weather numbers are published.
Weather source: Open-Meteo (free, no key; blends NOAA/NWS models for the US).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from deerdash.reveal import Reveal  # noqa: E402
from deerdash.window import excluded  # noqa: E402

OUT = ROOT / "site" / "weather.json"
PAST_DAYS = 30  # 5 shown day by day, plus 14/30-day totals
FUTURE_DAYS = 6  # today + next 5

WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Freezing fog",
       51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
       61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
       71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Rain showers",
       81: "Rain showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
       95: "Thunderstorms", 96: "Thunderstorms, hail", 99: "Thunderstorms, hail"}
DIRS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def camp_location() -> tuple[float, float]:
    """Average GPS of the club cameras (excluded cameras such as the Little Rock house are skipped)."""
    r = Reveal()
    r.login()
    ex = excluded()
    pts = []
    for c in r.cameras():
        g = c.get("gps") or {}
        if c.get("cameraId") in ex or not g.get("latitude"):
            continue
        pts.append((float(g["latitude"]), float(g["longitude"])))
    if not pts:
        raise RuntimeError("no club camera has GPS")
    return round(sum(p[0] for p in pts) / len(pts), 2), round(sum(p[1] for p in pts) / len(pts), 2)


def fetch(lat: float, lon: float) -> dict:
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=30, params={
        "latitude": lat, "longitude": lon, "timezone": "America/Chicago",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "precipitation_unit": "inch",
        "past_days": PAST_DAYS, "forecast_days": FUTURE_DAYS,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,"
                   "wind_speed_10m,wind_direction_10m,wind_gusts_10m,surface_pressure",
        "daily": "precipitation_sum,precipitation_probability_max,temperature_2m_max,temperature_2m_min,"
                 "weather_code,wind_speed_10m_max,wind_direction_10m_dominant,sunrise,sunset",
    })
    r.raise_for_status()
    return r.json()


def shape(d: dict) -> dict:
    c, dd = d["current"], d["daily"]
    today = c["time"][:10]
    days = [{
        "date": t, "rain": round(dd["precipitation_sum"][i] or 0, 2),
        "chance": dd["precipitation_probability_max"][i], "hi": dd["temperature_2m_max"][i],
        "lo": dd["temperature_2m_min"][i], "sky": WMO.get(dd["weather_code"][i], ""),
        "wind": dd["wind_speed_10m_max"][i],
        "wind_dir": DIRS[round((dd["wind_direction_10m_dominant"][i] or 0) / 22.5) % 16],
        "sunrise": dd["sunrise"][i][-5:], "sunset": dd["sunset"][i][-5:],
    } for i, t in enumerate(dd["time"])]
    past = [x for x in days if x["date"] < today]
    future = [x for x in days if x["date"] >= today]
    tot = lambda xs: round(sum(x["rain"] for x in xs), 2)  # noqa: E731
    return {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "source": "Open-Meteo (NOAA/NWS models)",
        "current": {
            "time": c["time"], "temp": round(c["temperature_2m"]), "feels": round(c["apparent_temperature"]),
            "humidity": c["relative_humidity_2m"], "sky": WMO.get(c["weather_code"], ""),
            "wind": round(c["wind_speed_10m"]), "gust": round(c["wind_gusts_10m"]),
            "wind_dir": DIRS[round(c["wind_direction_10m"] / 22.5) % 16],
            "pressure_inhg": round(c["surface_pressure"] * 0.02953, 2),
        },
        "past5": past[-5:], "next5": future[:6],
        "rain_5d": tot(past[-5:]), "rain_14d": tot(past[-14:]), "rain_30d": tot(past[-30:]),
        "rain_next5": tot(future[:6]),
    }


def main() -> None:
    try:
        lat, lon = camp_location()
        w = shape(fetch(lat, lon))
    except Exception as e:  # weather must never break the deer update
        print(f"weather: skipped ({type(e).__name__}: {e})")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(w, indent=1))
    print(f"weather: {w['current']['temp']}F {w['current']['sky']}; rain last 5d {w['rain_5d']} in, "
          f"next 5d {w['rain_next5']} in")


if __name__ == "__main__":
    main()

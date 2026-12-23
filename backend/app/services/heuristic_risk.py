"""Heuristic (rule-based) fire-weather risk assessment.

This is NOT a machine-learning prediction and has not been validated against outcomes. It applies
simple thresholds on current weather to indicate fire-favourable conditions. Units: °C, %, km/h, mm.
"""
from __future__ import annotations

from typing import Any, Optional

METHOD = "Rule-based thresholds on temperature, relative humidity, wind speed and precipitation (unvalidated)"


def assess(temperature: Optional[float], humidity: Optional[float], wind_speed: Optional[float], precipitation: Optional[float]) -> dict[str, Any]:
    missing = [n for n, v in (("temperature", temperature), ("humidity", humidity), ("wind_speed", wind_speed), ("precipitation", precipitation)) if v is None]
    if missing:
        return {
            "assessment_type": "heuristic",
            "available": False,
            "risk_level": None,
            "risk_score": None,
            "reason": f"Missing inputs: {', '.join(missing)}",
            "method": METHOD,
        }

    score = 0.0
    factors = []
    if temperature > 35:
        score += 0.4; factors.append(f"temperature {temperature:.1f}°C > 35")
    elif temperature > 30:
        score += 0.3; factors.append(f"temperature {temperature:.1f}°C > 30")
    elif temperature > 25:
        score += 0.2; factors.append(f"temperature {temperature:.1f}°C > 25")

    if humidity < 20:
        score += 0.4; factors.append(f"humidity {humidity:.0f}% < 20")
    elif humidity < 30:
        score += 0.3; factors.append(f"humidity {humidity:.0f}% < 30")
    elif humidity < 40:
        score += 0.2; factors.append(f"humidity {humidity:.0f}% < 40")

    if wind_speed > 30:
        score += 0.3; factors.append(f"wind {wind_speed:.1f} km/h > 30")
    elif wind_speed > 20:
        score += 0.2; factors.append(f"wind {wind_speed:.1f} km/h > 20")
    elif wind_speed > 10:
        score += 0.1; factors.append(f"wind {wind_speed:.1f} km/h > 10")

    if precipitation > 10:
        score -= 0.3; factors.append(f"precipitation {precipitation:.1f} mm > 10 (reduces risk)")
    elif precipitation > 5:
        score -= 0.2; factors.append(f"precipitation {precipitation:.1f} mm > 5 (reduces risk)")
    elif precipitation > 1:
        score -= 0.1; factors.append(f"precipitation {precipitation:.1f} mm > 1 (reduces risk)")

    score = max(0.0, min(1.0, score))
    level = "Low" if score < 0.25 else "Moderate" if score < 0.5 else "High" if score < 0.75 else "Very High"
    return {
        "assessment_type": "heuristic",
        "available": True,
        "risk_level": level,
        "risk_score": round(score, 3),
        "contributing_factors": factors,
        "inputs": {"temperature": temperature, "humidity": humidity, "wind_speed": wind_speed, "precipitation": precipitation},
        "method": METHOD,
    }

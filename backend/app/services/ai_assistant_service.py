"""Grounded AI assistant.

Order: local Ollama -> configured cloud fallback (only if AI_FALLBACK_ENABLED=true AND a key is set)
-> deterministic data-only summary. The model only receives platform data gathered here and is
instructed not to go beyond it. Output is never presented as verified emergency information.
"""
from __future__ import annotations

import json
import re
import time
import logging
from datetime import datetime, timedelta
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.fire_event import FireEvent
from app.services import heuristic_risk
from app.services.ai_safety import SAFETY_RESPONSE, classify_safety_question, sanitize_answer
from app.services.ingestion_service import fetch_and_store_current_weather, last_runs
from app.services.weather_service import WeatherUnavailable
from app.ml.features import cell_for_point
from app.ml.inference_service import get_ml_service

# Approximate town-centre coordinates (public gazetteer values) used only to map names to 0.25° grid cells.
PLACES = {
    "Ooty (Udhagamandalam)": (11.41, 76.70),
    "Coonoor": (11.35, 76.80),
    "Kotagiri": (11.42, 76.86),
    "Gudalur": (11.50, 76.49),
    "Masinagudi / Mudumalai": (11.57, 76.64),
    "Mettupalayam": (11.30, 76.94),
}
PLACE_ALIASES = {
    "ooty": "Ooty (Udhagamandalam)", "udhagamandalam": "Ooty (Udhagamandalam)", "udagamandalam": "Ooty (Udhagamandalam)",
    "coonoor": "Coonoor", "kotagiri": "Kotagiri", "gudalur": "Gudalur",
    "masinagudi": "Masinagudi / Mudumalai", "mudumalai": "Masinagudi / Mudumalai", "mettupalayam": "Mettupalayam",
}

NO_FIRE_CLAIM = re.compile(r"[^.\n]*\bno\s+(confirmed\s+|active\s+)?(wild)?fires?\s+(are|is)\s+(currently\s+)?(burning|active|present)[^.\n]*[.]?", re.I)
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
ANY_NUMBER = re.compile(r"\d+(?:\.\d+)?")  # looser: also digits inside identifiers such as "detections_7d"


def _collect_numbers(obj: Any, out: list[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, str):
        out.extend(float(x) for x in ANY_NUMBER.findall(obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _collect_numbers(str(k), out)
            _collect_numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect_numbers(v, out)


def grounding_check(answer: str, ctx: dict[str, Any], query: str) -> tuple[str, dict[str, Any]]:
    """Remove 'no fires are burning' claims; flag numbers that do not occur in the platform data.

    A number in the answer is accepted if it equals (after rounding to the same number of decimals)
    some value in the context, the question, or the system prompt, either as-is or as a percentage.
    """
    removed = [m.group(0).strip() for m in NO_FIRE_CLAIM.finditer(answer)]  # normally already removed by sanitize_answer
    cleaned = NO_FIRE_CLAIM.sub("", answer).strip() if removed else answer
    allowed: list[float] = []
    _collect_numbers(ctx, allowed)
    _collect_numbers(query, allowed)
    _collect_numbers(SYSTEM_PROMPT, allowed)
    unsupported = []
    for tok in NUMBER.findall(cleaned):
        n = float(tok)
        d = len(tok.split(".")[1]) if "." in tok else 0
        ok = any(abs(round(a, d) - n) < 1e-9 or abs(round(a * 100, d) - n) < 1e-9 for a in allowed)
        if not ok:
            unsupported.append(tok)
    return cleaned, {"removed_absence_claims": removed, "unsupported_numbers": unsupported, "passed": not unsupported}

logger = logging.getLogger(__name__)

DISCLAIMER = ("AI-generated summary of FIRELINE 360 platform data. Satellite detections are unverified thermal anomalies. "
              "This is not an official warning - follow local authorities (Forest Department, district administration, emergency number 112).")

SYSTEM_PROMPT = f"""You are the FIRELINE 360 wildfire-intelligence assistant for the {settings.region_name} region (India).
Rules:
- Use ONLY the JSON platform data provided. If something is not in the data, say it is not available.
- NASA FIRMS detections are satellite thermal anomalies, not confirmed wildfires. Never call them confirmed fires.
- No detections does NOT mean there is no fire (clouds, overpass timing, sensor limits). Never state that no fires are burning; say that no satellite detections were recorded and that this does not rule out fire.
- The heuristic risk is a simple rule-based indicator, not a validated prediction. Only describe ML output if ml.available is true.
- For a named town, use ONLY "places_in_question" (already looked up for you). If the town is not there, say its location is not mapped. Never use top_cells values for a town. Copy numbers exactly as given.
- Never give safety, evacuation, shelter, travel or stay/leave advice, and never say whether an area is safe. Do not invent numbers, places or official instructions. For emergencies, refer to local authorities.
- Be concise (under 200 words). Quote timestamps in UTC."""


_OLLAMA_STATS: dict[str, Any] = {"last_success_utc": None, "last_success_ms": None, "last_failure_utc": None, "last_failure_reason": None,
                                  "successes": 0, "failures": 0}


def ollama_stats() -> dict[str, Any]:
    """In-process record of real assistant inferences (since start). No prompt or answer text is kept."""
    return dict(_OLLAMA_STATS)


def _record_ollama(ok: bool, ms: float | None = None, reason: str | None = None) -> None:
    now = datetime.utcnow().isoformat() + "Z"
    if ok:
        _OLLAMA_STATS.update(last_success_utc=now, last_success_ms=ms, successes=_OLLAMA_STATS["successes"] + 1)
    else:
        _OLLAMA_STATS.update(last_failure_utc=now, last_failure_reason=reason, failures=_OLLAMA_STATS["failures"] + 1)


class AIAssistantService:
    def __init__(self, db: Session):
        self.db = db
        self._grid_cells: dict[str, dict[str, Optional[float]]] = {}

    def places_in_question(self, query: str) -> dict[str, Any]:
        """Deterministic lookup of named towns -> grid cell -> that cell's ML values (no LLM involved)."""
        q = query.lower()
        found: dict[str, Any] = {}
        for alias, name in PLACE_ALIASES.items():
            if re.search(rf"\b{alias}\b", q) and name not in found:
                la, lo = PLACES[name]
                cell = cell_for_point(la, lo, settings.bbox_tuple)
                entry: dict[str, Any] = {"lat": la, "lon": lo, "grid_cell": cell}
                if self._grid_cells.get(cell):
                    entry["ml_detection_probability_by_utc_date"] = self._grid_cells[cell]
                found[name] = entry
        return found

    def gather_context(self) -> dict[str, Any]:
        now = datetime.utcnow()
        ctx: dict[str, Any] = {"generated_at_utc": now.isoformat() + "Z", "region": settings.region_name, "bbox": settings.region_bbox}
        try:
            w = fetch_and_store_current_weather(self.db, settings.default_latitude, settings.default_longitude)
            ctx["weather"] = {k: w[k] for k in ("temperature", "humidity", "wind_speed", "wind_direction", "precipitation", "description")}
            ctx["weather"].update({"timestamp_utc": w["timestamp"].isoformat() + "Z", "units": "°C, %, km/h, degrees, mm", "source": "Open-Meteo"})
            ctx["heuristic_risk"] = heuristic_risk.assess(w["temperature"], w["humidity"], w["wind_speed"], w["precipitation"])
        except WeatherUnavailable as exc:
            ctx["weather"] = {"available": False, "error": str(exc)}
            ctx["heuristic_risk"] = heuristic_risk.assess(None, None, None, None)

        recent = (self.db.query(FireEvent).filter(FireEvent.detection_time >= now - timedelta(days=7))
                  .order_by(FireEvent.detection_time.desc()).all())
        ctx["satellite_detections_7d"] = {
            "count": len(recent),
            "high_confidence": sum(1 for r in recent if r.confidence_level == "high"),
            "latest": [
                {"time_utc": r.detection_time.isoformat() + "Z", "lat": round(r.latitude, 4), "lon": round(r.longitude, 4),
                 "confidence": r.confidence_level, "frp_mw": r.frp, "source": r.source}
                for r in recent[:15]
            ],
            "ingestion": last_runs(self.db)["firms"],
        }
        ml = get_ml_service()
        status = ml.get_model_status()
        ml_ctx: dict[str, Any] = {"available": status["model_loaded"], "reason_unavailable": status["reason_unavailable"]}
        if ml.available:
            grid = ml.predict_grid()
            if grid.get("available"):
                top = sorted(
                    ({"cell": c["cell_id"], "lat": c["lat_center"], "lon": c["lon_center"], **p}
                     for c in grid["cells"] if "predictions" in c for p in c["predictions"] if p.get("probability") is not None),
                    key=lambda x: x["probability"], reverse=True)[:5]
                self._grid_cells = {c["cell_id"]: {p["date"]: (round(p["probability"], 4) if p.get("probability") is not None else None)
                                                   for p in c["predictions"]} for c in grid["cells"] if "predictions" in c}
                ml_ctx.update({"interpretation": grid["interpretation"], "threshold": round(grid["threshold"], 4),
                               "today_utc": now.date().isoformat(), "tomorrow_utc": (now.date() + timedelta(days=1)).isoformat(),
                               "top_cells": [{**t, "probability": round(t["probability"], 4)} for t in top]})
        ctx["ml"] = ml_ctx
        return ctx

    @staticmethod
    def _user_message(query: str, ctx: dict[str, Any]) -> str:
        # Compact JSON keeps the prompt to roughly 1-2k tokens, well inside OLLAMA_NUM_CTX.
        return f"Platform data (JSON):\n{json.dumps(ctx, default=str, separators=(',', ':'))}\n\nQuestion: {query}"

    async def ollama_status(self) -> tuple[bool, Optional[str]]:
        """(ready, reason_if_not). Short timeouts so an absent server fails fast."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
                r = await client.get(f"{settings.ollama_base_url}/api/tags")
            if r.status_code != 200:
                return False, f"Ollama returned HTTP {r.status_code}"
            names = {m.get("name") for m in r.json().get("models", [])}
            # Get the selected model from discovery service
            from app.services.ollama_discovery_service import get_discovery_service
            discovery = get_discovery_service()
            wanted = discovery._selected_model or settings.ollama_model_name
            if not wanted:
                return False, "No Ollama model selected"
            if wanted not in names and f"{wanted}:latest" not in names:
                return False, f"Ollama model '{wanted}' is not installed (run: ollama pull {wanted})"
            return True, None
        except (httpx.HTTPError, ValueError):
            return False, f"Ollama is not reachable at {settings.ollama_base_url}"

    async def _ollama(self, query: str, ctx: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
        ready, reason = await self.ollama_status()
        if not ready:
            logger.info("Ollama skipped: %s", reason)
            return None, reason
        # Get the selected model from discovery service
        from app.services.ollama_discovery_service import get_discovery_service
        discovery = get_discovery_service()
        model_name = discovery._selected_model or settings.ollama_model_name
        if not model_name:
            return None, "No Ollama model selected"

        payload = {
            "model": model_name,
            "stream": False,
            "think": False,  # Qwen3: skip hidden reasoning tokens (faster, less VRAM time)
            "keep_alive": "10m",
            "options": {"temperature": 0.2, "num_predict": settings.ollama_num_predict, "num_ctx": settings.ollama_num_ctx},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": self._user_message(query, ctx)},
            ],
        }
        timeout = httpx.Timeout(float(settings.ollama_timeout_seconds), connect=3.0)
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(f"{settings.ollama_base_url}/api/chat", json=payload)
            if r.status_code != 200:
                logger.warning("Ollama returned HTTP %s", r.status_code)
                _record_ollama(False, reason=f"HTTP {r.status_code}")
                return None, f"Ollama returned HTTP {r.status_code}"
            text = (r.json().get("message") or {}).get("content") or ""
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
            _record_ollama(bool(text), round((time.perf_counter() - t0) * 1000), None if text else "empty answer")
            return (text or None), (None if text else "Ollama returned an empty answer")
        except httpx.TimeoutException:
            logger.warning("Ollama timed out after %ss", settings.ollama_timeout_seconds)
            _record_ollama(False, reason=f"timeout after {settings.ollama_timeout_seconds}s")
            return None, f"Ollama did not answer within {settings.ollama_timeout_seconds}s"
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("Ollama unavailable: %s", type(exc).__name__)
            _record_ollama(False, reason=type(exc).__name__)
            return None, f"Ollama request failed ({type(exc).__name__})"

    async def _fallback(self, query: str, ctx: dict[str, Any]) -> Optional[str]:
        if not settings.ai_fallback_usable or settings.ai_fallback_provider != "openai":
            return None
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.ai_fallback_api_key}"},
                    json={"model": settings.ai_fallback_model, "temperature": 0.2, "max_tokens": 512, "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": self._user_message(query, ctx)},
                    ]},
                )
            if r.status_code != 200:
                logger.warning("Cloud fallback returned HTTP %s", r.status_code)
                return None
            return r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            logger.warning("Cloud fallback failed: %s", type(exc).__name__)
            return None

    @staticmethod
    def data_only_answer(ctx: dict[str, Any], reason: Optional[str] = None) -> str:
        lines = [f"No language model answer is available ({reason or 'no model reachable'}), so here is the current platform data without AI interpretation:"]
        w = ctx.get("weather", {})
        if w.get("available") is False:
            lines.append(f"- Weather: unavailable ({w.get('error')}).")
        else:
            lines.append(f"- Weather ({w.get('timestamp_utc')}, Open-Meteo): {w.get('temperature')} °C, humidity {w.get('humidity')} %, "
                         f"wind {w.get('wind_speed')} km/h, precipitation {w.get('precipitation')} mm.")
        h = ctx.get("heuristic_risk", {})
        lines.append(f"- Heuristic fire-weather indicator (rule-based, unvalidated): {h.get('risk_level') or 'unavailable'}.")
        s = ctx.get("satellite_detections_7d", {})
        lines.append(f"- Stored NASA FIRMS detections in the last 7 days: {s.get('count', 0)} ({s.get('high_confidence', 0)} high confidence). "
                     "These are unverified thermal anomalies; zero detections does not rule out fire.")
        m = ctx.get("ml", {})
        lines.append("- ML detection-likelihood model: " + ("available, see Risk Analytics." if m.get("available") else f"not available ({m.get('reason_unavailable')})."))
        return "\n".join(lines)

    @staticmethod
    def _post_process(text: str, ctx: dict[str, Any], query: str) -> tuple[Optional[str], dict[str, Any], Optional[str]]:
        """Safety sanitizer, then numeric grounding check. Returns (text or None, check, rejection reason)."""
        text, removed = sanitize_answer(text)
        text, check = grounding_check(text, ctx, query)
        check.update(removed)
        if not check["passed"]:
            logger.warning("LLM answer rejected: unsupported numbers %s", check["unsupported_numbers"])
            return None, check, f"AI answer rejected by grounding check (numbers not in platform data: {', '.join(check['unsupported_numbers'][:5])})"
        if not text.strip():
            return None, check, "AI answer contained only removed safety advice or fire-status claims"
        return text, check, None

    async def answer(self, query: str) -> dict[str, Any]:
        is_safety, rules = classify_safety_question(query)
        if is_safety:
            # Deterministic: the language model is never asked whether an area is safe or what to do.
            return {
                "response": SAFETY_RESPONSE,
                "mode": "safety",
                "model": None,
                "ollama_unavailable_reason": None,
                "safety_rules_matched": rules,
                "grounding_check": None,
                "grounding": None,
                "disclaimer": "Fixed safety message (no AI). FIRELINE 360 does not assess personal safety.",
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }

        ctx = self.gather_context()
        places = self.places_in_question(query)
        if places:
            ctx["places_in_question"] = places
        mode, check = "ollama", None
        text, ollama_reason = await self._ollama(query, ctx)
        if text is not None:
            text, check, reject = self._post_process(text, ctx, query)
            ollama_reason = reject or ollama_reason
        if text is None:
            fb = await self._fallback(query, ctx)
            if fb is not None:
                text, check, reject = self._post_process(fb, ctx, query)
                ollama_reason = reject or ollama_reason
                mode = "cloud_fallback"
        if text is None:
            text = self.data_only_answer(ctx, ollama_reason)
            mode = "data_only"
        # Get the actual model name used
        from app.services.ollama_discovery_service import get_discovery_service
        discovery = get_discovery_service()
        actual_model = discovery._selected_model or settings.ollama_model_name if mode == "ollama" else (settings.ai_fallback_model if mode == "cloud_fallback" else None)

        return {
            "response": text,
            "mode": mode,
            "model": actual_model,
            "ollama_unavailable_reason": ollama_reason if mode != "ollama" else None,
            "safety_rules_matched": [],
            "grounding_check": check,
            "grounding": ctx,
            "disclaimer": DISCLAIMER if mode != "data_only" else DISCLAIMER.replace("AI-generated summary of", "Direct summary (no AI) of"),
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }

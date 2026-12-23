"""Place search for the location selector.

Order: coordinates typed by the user -> built-in gazetteer (offline, no third party) -> OpenStreetMap Nominatim, called
server-side so the browser's Content-Security-Policy can stay `connect-src 'self'`. Nominatim's usage policy is respected:
an identifying User-Agent, at most one request per second, and cached answers. Results always carry their source and
whether the point is inside the Nilgiris model region (the ML model makes no prediction outside it).
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from typing import Any

import httpx

from app.core.config import settings
from app.intelligence import geo

# Town centres (WGS84, ~0.01 deg). Used offline and for the quick-pick list.
GAZETTEER: list[dict[str, Any]] = [
    {"name": "Ooty (Udhagamandalam)", "aliases": ["ooty", "udhagamandalam", "udagamandalam"], "lat": 11.4102, "lon": 76.6950, "admin": "Nilgiris, Tamil Nadu"},
    {"name": "Coonoor", "aliases": ["coonoor"], "lat": 11.3530, "lon": 76.7959, "admin": "Nilgiris, Tamil Nadu"},
    {"name": "Kotagiri", "aliases": ["kotagiri"], "lat": 11.4210, "lon": 76.8610, "admin": "Nilgiris, Tamil Nadu"},
    {"name": "Gudalur", "aliases": ["gudalur"], "lat": 11.5030, "lon": 76.4910, "admin": "Nilgiris, Tamil Nadu"},
    {"name": "Masinagudi", "aliases": ["masinagudi", "mudumalai"], "lat": 11.5700, "lon": 76.6400, "admin": "Nilgiris, Tamil Nadu"},
    {"name": "Mettupalayam", "aliases": ["mettupalayam"], "lat": 11.2990, "lon": 76.9360, "admin": "Coimbatore, Tamil Nadu"},
    {"name": "Coimbatore", "aliases": ["coimbatore", "kovai"], "lat": 11.0168, "lon": 76.9558, "admin": "Tamil Nadu"},
    {"name": "Salem", "aliases": ["salem"], "lat": 11.6643, "lon": 78.1460, "admin": "Tamil Nadu"},
    {"name": "Chennai", "aliases": ["chennai", "madras"], "lat": 13.0827, "lon": 80.2707, "admin": "Tamil Nadu"},
]

COORDS = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "FIRELINE360/1.1 (wildfire decision-support; server-side geocoding)"

_lock = threading.Lock()
_last_call = 0.0
_cache: "OrderedDict[str, tuple[float, list[dict]]]" = OrderedDict()
CACHE_TTL_S, CACHE_MAX = 86400.0, 256


def _annotate(r: dict) -> dict:
    r["in_model_region"] = geo.in_bbox(r["lat"], r["lon"], settings.bbox_tuple)
    return r


def gazetteer_matches(q: str) -> list[dict]:
    ql = q.strip().lower()
    out = []
    for p in GAZETTEER:
        if any(a.startswith(ql) or ql in a for a in p["aliases"]) or ql in p["name"].lower():
            out.append(_annotate({"name": p["name"], "display_name": f"{p['name']}, {p['admin']}", "lat": p["lat"], "lon": p["lon"], "source": "gazetteer"}))
    return out


def _nominatim(q: str) -> tuple[list[dict], str | None]:
    """Returns (results, error). Never raises."""
    global _last_call
    key = q.strip().lower()
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL_S:
            _cache.move_to_end(key)
            return [dict(r) for r in hit[1]], None
        wait = 1.0 - (now - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()
    try:
        r = httpx.get(NOMINATIM_URL, params={"format": "jsonv2", "q": q, "limit": 5}, timeout=6.0,
                      headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
    except httpx.HTTPError as e:
        return [], f"OpenStreetMap search unreachable ({type(e).__name__})"
    if r.status_code != 200:
        return [], f"OpenStreetMap search returned HTTP {r.status_code}"
    try:
        rows = r.json()
        results = [{"name": (row.get("name") or str(row.get("display_name", "")).split(",")[0]).strip(),
                    "display_name": str(row.get("display_name", "")), "lat": float(row["lat"]), "lon": float(row["lon"]),
                    "source": "openstreetmap"} for row in rows if "lat" in row and "lon" in row]
    except (ValueError, TypeError, KeyError):
        return [], "OpenStreetMap search returned an unreadable answer"
    with _lock:
        _cache[key] = (time.time(), results)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return [dict(x) for x in results], None


def search(q: str, external: bool | None = None) -> dict:
    q = q.strip()
    m = COORDS.match(q)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return {"query": q, "results": [], "external": {"used": False, "error": None}, "note": "Coordinates out of range"}
        return {"query": q, "results": [_annotate({"name": f"{lat:.4f}, {lon:.4f}", "display_name": "Coordinates entered", "lat": lat, "lon": lon,
                                                     "source": "coordinates"})], "external": {"used": False, "error": None}}
    results = gazetteer_matches(q)
    use_ext = settings.geocoding_external_enabled if external is None else external
    ext: dict[str, Any] = {"used": False, "error": None}
    if use_ext and len(q) >= 3 and len(results) < 3:
        found, err = _nominatim(q)
        ext = {"used": True, "error": err, "provider": "OpenStreetMap Nominatim", "attribution": "© OpenStreetMap contributors (ODbL)"}
        seen = {(round(r["lat"], 2), round(r["lon"], 2)) for r in results}
        for r in found:
            if (round(r["lat"], 2), round(r["lon"], 2)) not in seen:
                results.append(_annotate(r))
    return {"query": q, "results": results[:8], "external": ext}

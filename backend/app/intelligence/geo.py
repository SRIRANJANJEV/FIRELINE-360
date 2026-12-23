"""Reusable geospatial utilities. Precision is always reported with a result; no utility adds precision the source lacks.

Two coordinate systems exist and are never mixed:
- Geographic WGS84 (Nilgiris region, FIRMS, Open-Meteo, stations).
- BLACKOUT local grid: 64x64 cells of 100 m, x/y in metres from the grid origin. It has NO geographic reference, so
  no lat/lon is ever produced for BLACKOUT cells.
"""
from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088
NILGIRIS_STEP_DEG = 0.25
BLACKOUT_GRID, BLACKOUT_CELL_M = 64, 100.0

LAYERS = [
    {"id": "firms_detections", "kind": "observation", "crs": "EPSG:4326", "geometry": "point (pixel centre)",
     "precision": "VIIRS ~375 m, MODIS ~1 km pixel; the fire may be anywhere inside the pixel"},
    {"id": "incidents", "kind": "incident", "crs": "EPSG:4326", "geometry": "point", "precision": "as entered by the operator"},
    {"id": "nilgiris_ml_grid", "kind": "prediction", "crs": "EPSG:4326", "geometry": "0.25 deg cells (~28 km)",
     "precision": "one value per cell; no sub-cell interpolation"},
    {"id": "weather_points", "kind": "environment", "crs": "EPSG:4326", "geometry": "point", "precision": "NWP model grid ~9-11 km"},
    {"id": "sensor_points", "kind": "environment", "crs": "EPSG:4326", "geometry": "point", "precision": "as declared by the provider"},
    {"id": "blackout_grid", "kind": "simulation", "crs": "local metres (unreferenced)", "geometry": "64x64 cells of 100 m",
     "precision": "cell; cannot be placed on a geographic map"},
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def parse_bbox(bbox: str | None) -> tuple[float, float, float, float] | None:
    """'west,south,east,north' -> tuple; validates ordering and ranges."""
    if not bbox:
        return None
    try:
        w, s, e, n = (float(x) for x in bbox.split(","))
    except ValueError:
        raise ValueError("bbox must be 'west,south,east,north'")
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ValueError("bbox must satisfy west<east, south<north within WGS84 ranges")
    return w, s, e, n


def in_bbox(lat: float, lon: float, bbox: tuple[float, float, float, float]) -> bool:
    w, s, e, n = bbox
    return w <= lon <= e and s <= lat <= n


def nilgiris_cell(lat: float, lon: float, region: tuple[float, float, float, float]) -> dict | None:
    """The Nilgiris model cell containing a point (same rule as the engine: app.ml.features.cell_for_point)."""
    from app.ml.features import build_grid, cell_for_point
    cid = cell_for_point(lat, lon, region)
    if cid is None:
        return None
    cell = next(c for c in build_grid(region) if c.cell_id == cid)  # the engine's own grid, incl. edge clamping
    return {"cell_id": cid, "centre": {"lat": cell.lat_center, "lon": cell.lon_center},
            "bounds": {"south": cell.south, "west": cell.west, "north": cell.south + NILGIRIS_STEP_DEG, "east": cell.west + NILGIRIS_STEP_DEG},
            "precision": "0.25 deg cell (~28 km); value applies to the whole cell"}


def blackout_cell(cell_id: str) -> dict:
    """BLACKOUT cell id -> row/col and local metre coordinates of the cell (no geographic coordinates exist)."""
    if not (isinstance(cell_id, str) and cell_id.startswith("C") and cell_id[1:].isdigit()):
        raise ValueError("cell id must look like C0000..C4095")
    n = int(cell_id[1:])
    if not 0 <= n < BLACKOUT_GRID ** 2:
        raise ValueError("cell id out of range")
    r, c = divmod(n, BLACKOUT_GRID)
    return {"cell_id": cell_id, "row": r, "col": c, "x_min_m": c * BLACKOUT_CELL_M, "y_min_m": r * BLACKOUT_CELL_M,
            "x_centre_m": c * BLACKOUT_CELL_M + 50, "y_centre_m": r * BLACKOUT_CELL_M + 50, "crs": "local metres (unreferenced)"}


def blackout_cell_at(x_m: float, y_m: float) -> str:
    if not (0 <= x_m < BLACKOUT_GRID * BLACKOUT_CELL_M and 0 <= y_m < BLACKOUT_GRID * BLACKOUT_CELL_M):
        raise ValueError("point outside the 6.4 km BLACKOUT grid")
    return f"C{int(y_m // BLACKOUT_CELL_M) * BLACKOUT_GRID + int(x_m // BLACKOUT_CELL_M):04d}"

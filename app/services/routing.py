import hashlib
import json
import math
import requests
from flask import current_app
from app.extensions import db
from app.models import ServiceCache
from app.services.seed import get_setting


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance between two WGS84 points in kilometers."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _cache_key(service_type: str, payload: dict) -> str:
    raw = json.dumps({"s": service_type, "p": payload}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_fallback_matrix(coords: list[tuple[float, float]]) -> dict:
    """
    Build an approximate distance/duration matrix using Haversine distance
    multiplied by a configurable urban road circuity factor.
    Clearly labelled as fallback_haversine, never presented as OSRM road output.
    """
    circuity = float(get_setting("fallback_circuity_factor", 1.30) or 1.30)
    avg_speed_kmh = float(get_setting("default_avg_speed_kmh", 24.0) or 24.0)
    if avg_speed_kmh <= 0:
        avg_speed_kmh = 24.0

    n = len(coords)
    distances_km = [[0.0] * n for _ in range(n)]
    durations_min = [[0.0] * n for _ in range(n)]

    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            dist = haversine_km(coords[i][0], coords[i][1], coords[j][0], coords[j][1]) * circuity
            dur = (dist / avg_speed_kmh) * 60.0
            distances_km[i][j] = round(dist, 3)
            durations_min[i][j] = round(dur, 2)

    return {
        "distances_km": distances_km,
        "durations_min": durations_min,
        "routing_source": "fallback_haversine",
        "warning": (
            f"OSRM road-routing service unavailable or returned incomplete road paths. "
            f"Using straight-line Haversine approximation (x{circuity:.2f} circuity, {avg_speed_kmh:.0f} km/h avg speed). "
            f"Results are approximate and NOT actual OpenStreetMap road routes."
        ),
    }


def get_distance_time_matrix(coords: list[tuple[float, float]], force_fallback: bool = False) -> dict:
    """
    Retrieve road distance (km) and travel time (minutes) matrix via OSRM Table API.
    Falls back cleanly with explicit warning if OSRM is unreachable, times out, or fails.
    `coords` is a list of (lat, lng) tuples, where index 0 is typically the depot.
    """
    n = len(coords)
    if n < 2:
        return {
            "distances_km": [[0.0] * n for _ in range(n)],
            "durations_min": [[0.0] * n for _ in range(n)],
            "routing_source": "osrm",
            "warning": None,
        }

    if force_fallback:
        return build_fallback_matrix(coords)

    base_url = (get_setting("osrm_base_url") or current_app.config.get("OSRM_BASE_URL", "https://router.project-osrm.org")).rstrip("/")
    rounded_coords = [(round(lat, 6), round(lng, 6)) for lat, lng in coords]
    ckey = _cache_key("osrm_table", {"base": base_url, "coords": rounded_coords})

    cached = db.session.get(ServiceCache, ckey)
    if cached:
        data = json.loads(cached.payload_json)
        data["cached"] = True
        return data

    # OSRM expects lon,lat;lon,lat...
    coord_str = ";".join(f"{lng},{lat}" for lat, lng in rounded_coords)
    url = f"{base_url}/table/v1/driving/{coord_str}"
    timeout = current_app.config.get("ROUTING_TIMEOUT_SECONDS", 12)

    try:
        resp = requests.get(
            url,
            params={"annotations": "distance,duration"},
            timeout=timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != "Ok":
            raise ValueError(f"OSRM error code: {payload.get('code')} - {payload.get('message', '')}")

        raw_distances = payload.get("distances")
        raw_durations = payload.get("durations")
        if not raw_distances or not raw_durations or len(raw_distances) != n:
            raise ValueError("Incomplete matrix returned by OSRM")

        # Validate no null road paths exist
        distances_km = []
        durations_min = []
        for i in range(n):
            row_d = []
            row_t = []
            for j in range(n):
                d_val = raw_distances[i][j]
                t_val = raw_durations[i][j]
                if d_val is None or t_val is None:
                    raise ValueError(f"Missing road path between node {i} and {j}")
                row_d.append(round(float(d_val) / 1000.0, 3))
                row_t.append(round(float(t_val) / 60.0, 2))
            distances_km.append(row_d)
            durations_min.append(row_t)

        result = {
            "distances_km": distances_km,
            "durations_min": durations_min,
            "routing_source": "osrm",
            "warning": None,
        }
        db.session.merge(
            ServiceCache(
                cache_key=ckey,
                service_type="osrm_table",
                payload_json=json.dumps(result),
            )
        )
        db.session.commit()
        return result

    except Exception as exc:
        fb = build_fallback_matrix(coords)
        fb["warning"] = f"OSRM Table API failed ({exc}). " + fb["warning"]
        return fb


def get_route_geometry(ordered_coords: list[tuple[float, float]], force_fallback: bool = False) -> dict:
    """
    Retrieve actual road route geometry via OSRM Route API for an ordered stop sequence.
    Returns `coordinates` as [[lat, lng], ...], `is_fallback` bool, and optional warning.
    """
    if len(ordered_coords) < 2:
        return {
            "coordinates": [[lat, lng] for lat, lng in ordered_coords],
            "is_fallback": False,
        }

    if force_fallback:
        return {
            "coordinates": [[round(lat, 6), round(lng, 6)] for lat, lng in ordered_coords],
            "is_fallback": True,
        }

    base_url = (get_setting("osrm_base_url") or current_app.config.get("OSRM_BASE_URL", "https://router.project-osrm.org")).rstrip("/")
    rounded = [(round(lat, 6), round(lng, 6)) for lat, lng in ordered_coords]
    ckey = _cache_key("osrm_route", {"base": base_url, "coords": rounded})

    cached = db.session.get(ServiceCache, ckey)
    if cached:
        return json.loads(cached.payload_json)

    coord_str = ";".join(f"{lng},{lat}" for lat, lng in rounded)
    url = f"{base_url}/route/v1/driving/{coord_str}"
    timeout = current_app.config.get("ROUTING_TIMEOUT_SECONDS", 12)

    try:
        resp = requests.get(
            url,
            params={"overview": "full", "geometries": "geojson"},
            timeout=timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != "Ok" or not payload.get("routes"):
            raise ValueError(f"OSRM route failed: {payload.get('code')}")

        geojson_coords = payload["routes"][0]["geometry"]["coordinates"]
        # Convert GeoJSON [lng, lat] -> Leaflet [lat, lng]
        latlngs = [[round(c[1], 6), round(c[0], 6)] for c in geojson_coords]
        result = {"coordinates": latlngs, "is_fallback": False}

        db.session.merge(
            ServiceCache(
                cache_key=ckey,
                service_type="osrm_route",
                payload_json=json.dumps(result),
            )
        )
        db.session.commit()
        return result
    except Exception:
        return {
            "coordinates": [[round(lat, 6), round(lng, 6)] for lat, lng in rounded],
            "is_fallback": True,
        }

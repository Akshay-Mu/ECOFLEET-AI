import hashlib
import json
import time
import requests
from flask import current_app
from app.extensions import db
from app.models import ServiceCache
from app.services.seed import get_setting

_last_nominatim_call = 0.0


def _cache_key(service_type: str, params: dict) -> str:
    raw = json.dumps({"s": service_type, "p": params}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def geocode_address(address: str, limit: int = 5) -> dict:
    """
    Convert an address query into candidate coordinates using Nominatim (OpenStreetMap).
    Caches results in SQLite to respect Nominatim rate limits.
    """
    query = (address or "").strip()
    if len(query) < 3:
        return {"ok": False, "error": "Please enter at least 3 characters to search.", "results": []}

    base_url = (get_setting("nominatim_base_url") or current_app.config.get("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")).rstrip("/")
    ckey = _cache_key("nominatim_search", {"base": base_url, "q": query.lower(), "limit": limit})
    cached = db.session.get(ServiceCache, ckey)
    if cached:
        return {"ok": True, "cached": True, "results": json.loads(cached.payload_json)}

    # Respect 1 request/sec Nominatim policy
    global _last_nominatim_call
    elapsed = time.time() - _last_nominatim_call
    if elapsed < 1.05:
        time.sleep(1.05 - elapsed)

    headers = {
        "User-Agent": current_app.config.get("NOMINATIM_USER_AGENT", "EcoFleetAI/1.0 (municipal-demo)")
    }
    timeout = current_app.config.get("ROUTING_TIMEOUT_SECONDS", 12)

    try:
        resp = requests.get(
            f"{base_url}/search",
            params={"q": query, "format": "json", "limit": limit, "addressdetails": 1},
            headers=headers,
            timeout=timeout,
        )
        _last_nominatim_call = time.time()
        resp.raise_for_status()
        raw_items = resp.json()
        results = [
            {
                "display_name": item.get("display_name", ""),
                "latitude": float(item["lat"]),
                "longitude": float(item["lon"]),
                "type": item.get("type", ""),
            }
            for item in raw_items
            if "lat" in item and "lon" in item
        ]
        if results:
            db.session.merge(
                ServiceCache(
                    cache_key=ckey,
                    service_type="nominatim_search",
                    payload_json=json.dumps(results),
                )
            )
            db.session.commit()
        return {"ok": True, "cached": False, "results": results}
    except requests.Timeout:
        return {"ok": False, "error": "Geocoding service timed out. You can still enter coordinates or click on the map.", "results": []}
    except requests.RequestException as exc:
        return {"ok": False, "error": f"Geocoding service unavailable ({exc.__class__.__name__}). Use map click or manual coordinates.", "results": []}
    except (ValueError, KeyError) as exc:
        return {"ok": False, "error": f"Invalid response from geocoding service: {exc}", "results": []}


def reverse_geocode(lat: float, lng: float) -> dict:
    """Reverse-geocode latitude/longitude into a human-readable address."""
    try:
        lat = float(lat)
        lng = float(lng)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Invalid coordinates."}

    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return {"ok": False, "error": "Coordinates out of valid range."}

    base_url = (get_setting("nominatim_base_url") or current_app.config.get("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")).rstrip("/")
    ckey = _cache_key("nominatim_reverse", {"base": base_url, "lat": round(lat, 5), "lng": round(lng, 5)})
    cached = db.session.get(ServiceCache, ckey)
    if cached:
        return {"ok": True, "cached": True, **json.loads(cached.payload_json)}

    global _last_nominatim_call
    elapsed = time.time() - _last_nominatim_call
    if elapsed < 1.05:
        time.sleep(1.05 - elapsed)

    headers = {
        "User-Agent": current_app.config.get("NOMINATIM_USER_AGENT", "EcoFleetAI/1.0 (municipal-demo)")
    }
    timeout = current_app.config.get("ROUTING_TIMEOUT_SECONDS", 12)

    try:
        resp = requests.get(
            f"{base_url}/reverse",
            params={"lat": lat, "lon": lng, "format": "json"},
            headers=headers,
            timeout=timeout,
        )
        _last_nominatim_call = time.time()
        resp.raise_for_status()
        data = resp.json()
        payload = {"address": data.get("display_name", f"{lat:.5f}, {lng:.5f}")}
        db.session.merge(
            ServiceCache(
                cache_key=ckey,
                service_type="nominatim_reverse",
                payload_json=json.dumps(payload),
            )
        )
        db.session.commit()
        return {"ok": True, "cached": False, **payload}
    except requests.RequestException:
        return {"ok": False, "address": f"{lat:.5f}, {lng:.5f}", "error": "Reverse geocoding unavailable; coordinates retained."}

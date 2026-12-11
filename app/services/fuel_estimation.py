from app.models import FUEL_UNIT_MAP


def estimate_route_fuel_and_cost(
    segments: list[dict],
    consumption_per_100km: float,
    capacity_kg: float,
    fuel_type: str,
    fuel_price_per_unit: float,
    load_sensitivity_alpha: float = 0.25,
    driver_hourly_cost: float = 180.0,
) -> dict:
    """
    Calculate transparent, segment-by-segment fuel or electricity consumption
    accounting for cumulative waste load carried on each road segment.

    Formula per segment:
        load_ratio = min(1.0, max(0.0, load_carried_kg / capacity_kg))
        load_factor = 1.0 + alpha * load_ratio
        fuel_used = (distance_km / 100.0) * consumption_per_100km * load_factor

    `segments` is a list of dicts:
        {
            "from_name": str,
            "to_name": str,
            "distance_km": float,
            "duration_min": float,
            "load_carried_kg": float,
        }
    """
    unit_info = FUEL_UNIT_MAP.get(fuel_type, FUEL_UNIT_MAP["Diesel"])
    unit = unit_info["unit"]
    cap = max(float(capacity_kg or 1.0), 1.0)
    alpha = max(0.0, float(load_sensitivity_alpha))
    rate = max(0.0, float(consumption_per_100km))
    price = max(0.0, float(fuel_price_per_unit))
    hourly_cost = max(0.0, float(driver_hourly_cost))

    total_distance_km = 0.0
    total_travel_min = 0.0
    total_service_min = 0.0
    total_fuel = 0.0
    base_unloaded_fuel = 0.0
    segment_details = []

    for idx, seg in enumerate(segments, start=1):
        dist_km = max(0.0, float(seg.get("distance_km", 0.0)))
        dur_min = max(0.0, float(seg.get("duration_min", 0.0)))
        svc_min = max(0.0, float(seg.get("service_duration_min", 0.0)))
        load_kg = max(0.0, float(seg.get("load_carried_kg", 0.0)))

        load_ratio = min(1.0, load_kg / cap)
        load_factor = 1.0 + (alpha * load_ratio)
        unloaded_seg_fuel = (dist_km / 100.0) * rate
        seg_fuel = unloaded_seg_fuel * load_factor

        total_distance_km += dist_km
        total_travel_min += dur_min
        total_service_min += svc_min
        base_unloaded_fuel += unloaded_seg_fuel
        total_fuel += seg_fuel

        segment_details.append({
            "segment_index": idx,
            "from_name": seg.get("from_name", ""),
            "to_name": seg.get("to_name", ""),
            "distance_km": round(dist_km, 3),
            "travel_time_min": round(dur_min, 2),
            "load_carried_kg": round(load_kg, 1),
            "load_ratio_pct": round(load_ratio * 100.0, 1),
            "load_adjustment_factor": round(load_factor, 4),
            "base_fuel_unloaded": round(unloaded_seg_fuel, 4),
            "fuel_used": round(seg_fuel, 4),
            "fuel_unit": unit,
        })

    total_duration_min = total_travel_min + total_service_min
    fuel_cost = total_fuel * price
    crew_overhead_cost = (total_duration_min / 60.0) * hourly_cost
    operating_cost = fuel_cost + crew_overhead_cost

    return {
        "total_distance_km": round(total_distance_km, 3),
        "travel_time_min": round(total_travel_min, 2),
        "service_time_min": round(total_service_min, 2),
        "total_duration_min": round(total_duration_min, 2),
        "base_unloaded_fuel": round(base_unloaded_fuel, 4),
        "load_penalty_fuel": round(total_fuel - base_unloaded_fuel, 4),
        "fuel_consumed": round(total_fuel, 4),
        "fuel_unit": unit,
        "fuel_cost": round(fuel_cost, 2),
        "crew_overhead_cost": round(crew_overhead_cost, 2),
        "operating_cost": round(operating_cost, 2),
        "data_basis": "Calculated from entered vehicle consumption rate + segment load ratio assumption",
        "segments": segment_details,
    }

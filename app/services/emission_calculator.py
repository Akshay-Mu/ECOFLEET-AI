def calculate_route_emissions(
    fuel_consumed: float,
    fuel_type: str,
    emission_factor_per_unit: float,
    total_distance_km: float = 0.0,
    stops_count: int = 0,
) -> dict:
    """
    Calculate estimated CO2e emissions from fuel/electricity consumed.

    For Electric vehicles, emissions represent indirect electricity grid emissions
    and are separated from direct tailpipe emissions.
    All results are clearly labelled as estimates based on configured factors.
    """
    fuel = max(0.0, float(fuel_consumed or 0.0))
    factor = max(0.0, float(emission_factor_per_unit or 0.0))
    emissions_kg = fuel * factor
    is_electric = (fuel_type or "").strip().lower() == "electric"

    tailpipe_kg = 0.0 if is_electric else emissions_kg
    electricity_kg = emissions_kg if is_electric else 0.0

    emissions_per_km = (emissions_kg / total_distance_km) if total_distance_km > 0 else 0.0
    emissions_per_point = (emissions_kg / stops_count) if stops_count > 0 else 0.0

    return {
        "emissions_kg": round(emissions_kg, 3),
        "tailpipe_emissions_kg": round(tailpipe_kg, 3),
        "electricity_emissions_kg": round(electricity_kg, 3),
        "is_electricity_emission": is_electric,
        "emission_scope": "electricity_indirect" if is_electric else "tailpipe",
        "emission_factor_used": round(factor, 4),
        "emissions_per_km": round(emissions_per_km, 3),
        "emissions_per_point": round(emissions_per_point, 3),
        "estimate_disclaimer": "Estimated CO2e based on configured emission factor and fuel assumptions.",
    }

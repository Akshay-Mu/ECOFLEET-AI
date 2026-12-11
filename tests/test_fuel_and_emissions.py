import pytest
from app.services.fuel_estimation import estimate_route_fuel_and_cost
from app.services.emission_calculator import calculate_route_emissions


def test_load_adjusted_fuel_estimation_diesel():
    segments = [
        {"from_name": "Depot", "to_name": "Stop 1", "distance_km": 10.0, "duration_min": 20.0, "service_duration_min": 10.0, "load_carried_kg": 0.0},
        {"from_name": "Stop 1", "to_name": "Depot", "distance_km": 10.0, "duration_min": 20.0, "service_duration_min": 0.0, "load_carried_kg": 1000.0},
    ]
    res = estimate_route_fuel_and_cost(
        segments=segments,
        consumption_per_100km=20.0,
        capacity_kg=2000.0,
        fuel_type="Diesel",
        fuel_price_per_unit=90.0,
        load_sensitivity_alpha=0.25,
        driver_hourly_cost=120.0,
    )
    # Seg 1: (10/100)*20*(1 + 0.25*0) = 2.0 L
    # Seg 2: (10/100)*20*(1 + 0.25*0.5) = 2.25 L
    assert res["fuel_consumed"] == pytest.approx(4.25, rel=1e-4)
    assert res["base_unloaded_fuel"] == pytest.approx(4.0, rel=1e-4)
    assert res["load_penalty_fuel"] == pytest.approx(0.25, rel=1e-4)
    assert res["fuel_unit"] == "L"
    assert res["fuel_cost"] == pytest.approx(4.25 * 90.0, rel=1e-4)
    # Total duration = 50 min => 50/60 * 120 = 100.0 crew cost
    assert res["crew_overhead_cost"] == pytest.approx(100.0, rel=1e-4)
    assert res["operating_cost"] == pytest.approx(4.25 * 90.0 + 100.0, rel=1e-4)


def test_emission_calculator_tailpipe_vs_electric():
    diesel_em = calculate_route_emissions(
        fuel_consumed=10.0,
        fuel_type="Diesel",
        emission_factor_per_unit=2.68,
        total_distance_km=50.0,
        stops_count=5,
    )
    assert diesel_em["is_electricity_emission"] is False
    assert diesel_em["tailpipe_emissions_kg"] == pytest.approx(26.8, rel=1e-4)
    assert diesel_em["electricity_emissions_kg"] == 0.0
    assert diesel_em["emissions_per_km"] == pytest.approx(26.8 / 50.0, rel=1e-3)
    assert diesel_em["emissions_per_point"] == pytest.approx(26.8 / 5.0, rel=1e-3)

    ev_em = calculate_route_emissions(
        fuel_consumed=20.0,
        fuel_type="Electric",
        emission_factor_per_unit=0.72,
        total_distance_km=40.0,
        stops_count=4,
    )
    assert ev_em["is_electricity_emission"] is True
    assert ev_em["tailpipe_emissions_kg"] == 0.0
    assert ev_em["electricity_emissions_kg"] == pytest.approx(14.4, rel=1e-4)

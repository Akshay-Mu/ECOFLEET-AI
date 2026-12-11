from types import SimpleNamespace
from app.services.baseline import generate_baseline_plan
from app.services.optimization import optimize_routes_ortools


def _make_fixtures():
    depot = SimpleNamespace(id=1, name="Depot", shift_start_time="06:00")
    vehicles = [
        SimpleNamespace(
            id=1, name="Diesel Truck", fuel_type="Diesel", capacity_kg=1500.0,
            consumption_per_100km=25.0, fuel_price_per_unit=90.0,
            emission_factor_per_unit=2.68, max_working_hours=8.0,
            unit_info={"unit": "L", "consumption_unit": "L/100 km"}
        ),
        SimpleNamespace(
            id=2, name="EV Loader", fuel_type="Electric", capacity_kg=1200.0,
            consumption_per_100km=50.0, fuel_price_per_unit=8.5,
            emission_factor_per_unit=0.72, max_working_hours=8.0,
            unit_info={"unit": "kWh", "consumption_unit": "kWh/100 km"}
        ),
    ]
    points = [
        SimpleNamespace(id=1, point_code="CP-1", name="Point 1", waste_kg=600.0, service_duration_min=10, priority="High", time_window_start="06:15", time_window_end="09:00"),
        SimpleNamespace(id=2, point_code="CP-2", name="Point 2", waste_kg=500.0, service_duration_min=10, priority="Medium", time_window_start=None, time_window_end=None),
        SimpleNamespace(id=3, point_code="CP-3", name="Point 3", waste_kg=700.0, service_duration_min=10, priority="Critical", time_window_start=None, time_window_end=None),
        SimpleNamespace(id=4, point_code="CP-4", name="Point 4", waste_kg=400.0, service_duration_min=10, priority="Low", time_window_start=None, time_window_end=None),
    ]
    # Symmetric 5x5 distance (km) & duration (min) matrix
    distances = [
        [0.0, 5.0, 7.0, 12.0, 10.0],
        [5.0, 0.0, 3.0, 9.0, 8.0],
        [7.0, 3.0, 0.0, 8.0, 6.0],
        [12.0, 9.0, 8.0, 0.0, 4.0],
        [10.0, 8.0, 6.0, 4.0, 0.0],
    ]
    durations = [[d * 2.5 for d in row] for row in distances]
    return depot, vehicles, points, distances, durations


def test_baseline_respects_capacity_and_assigns_all():
    depot, vehicles, points, distances, durations = _make_fixtures()
    res = generate_baseline_plan(depot, vehicles, points, distances, durations)
    assert res["feasible"] is True
    assert len(res["unassigned"]) == 0
    assigned = [idx for r in res["routes"] for idx in r["point_indices"]]
    assert sorted(assigned) == [0, 1, 2, 3]
    for r in res["routes"]:
        load = sum(points[idx].waste_kg for idx in r["point_indices"])
        assert load <= r["vehicle"].capacity_kg


def test_ortools_assigns_all_points_and_respects_constraints():
    depot, vehicles, points, distances, durations = _make_fixtures()
    for mode in ["balanced", "min_distance", "min_emissions", "min_cost"]:
        res = optimize_routes_ortools(
            depot, vehicles, points, distances, durations, priority_mode=mode
        )
        assert res["feasible"] is True
        assert len(res["unassigned"]) == 0
        assigned = [idx for r in res["routes"] for idx in r["point_indices"]]
        assert sorted(assigned) == [0, 1, 2, 3]
        for r in res["routes"]:
            load = sum(points[idx].waste_kg for idx in r["point_indices"])
            assert load <= r["vehicle"].capacity_kg
            assert r["return_arrival_min"] <= r["vehicle"].max_working_hours * 60.0


def test_ortools_reports_unassigned_reason_when_over_capacity():
    depot, vehicles, points, distances, durations = _make_fixtures()
    # Add an oversized point exceeding max vehicle capacity (1500 kg)
    points.append(
        SimpleNamespace(id=5, point_code="CP-5", name="Oversized Point", waste_kg=2500.0, service_duration_min=10, priority="Low", time_window_start=None, time_window_end=None)
    )
    for row in distances:
        row.append(5.0)
    distances.append([5.0] * 6)
    distances[-1][-1] = 0.0
    durations = [[d * 2.5 for d in row] for row in distances]

    res = optimize_routes_ortools(depot, vehicles, points, distances, durations)
    assert res["feasible"] is False
    assert len(res["unassigned"]) == 1
    assert res["unassigned"][0]["name"] == "Oversized Point"
    assert "exceeds largest selected vehicle capacity" in res["unassigned"][0]["reason"]

from datetime import datetime, date
import json
from app.extensions import db
from app.models import (
    RoutePlan,
    OptimizationResult,
    VehicleRoute,
    RouteStop,
    EmissionFactor,
    ROUTE_COLORS,
    FUEL_UNIT_MAP,
)
from app.services.seed import get_setting
from app.services.routing import get_distance_time_matrix, get_route_geometry
from app.services.baseline import generate_baseline_plan
from app.services.optimization import optimize_routes_ortools
from app.services.fuel_estimation import estimate_route_fuel_and_cost
from app.services.emission_calculator import calculate_route_emissions


def _materialize_plan_variant(
    route_plan: RoutePlan,
    plan_type: str,
    plan_output: dict,
    depot,
    collection_points: list,
    distances_km: list[list[float]],
    durations_min: list[list[float]],
    routing_source: str,
    load_sensitivity_alpha: float,
    driver_hourly_cost: float,
) -> OptimizationResult:
    """
    Evaluate segment-level fuel, operating cost, emissions, and road geometry
    for a generated plan ('baseline' or 'optimized') and persist to SQLite.
    """
    total_distance_km = 0.0
    total_travel_min = 0.0
    total_service_min = 0.0
    total_duration_min = 0.0
    total_waste_kg = 0.0
    total_fuel_cost = 0.0
    total_operating_cost = 0.0
    total_emissions_kg = 0.0
    tailpipe_emissions_kg = 0.0
    electricity_emissions_kg = 0.0
    fuel_breakdown = {}
    assigned_points_count = 0

    force_fallback = routing_source == "fallback_haversine"

    for r_idx, r_data in enumerate(plan_output["routes"]):
        vehicle = r_data["vehicle"]
        pt_indices = r_data["point_indices"]
        timings = r_data["stop_timings"]
        color = ROUTE_COLORS[r_idx % len(ROUTE_COLORS)]

        # Build ordered nodes: [0 (depot), node1, node2, ..., 0 (depot)]
        ordered_nodes = [0] + [idx + 1 for idx in pt_indices] + [0]
        ordered_coords = [(depot.latitude, depot.longitude)] + [
            (collection_points[idx].latitude, collection_points[idx].longitude)
            for idx in pt_indices
        ] + [(depot.latitude, depot.longitude)]

        # Build segments with progressive waste load carried
        segments = []
        running_load_kg = 0.0
        for s_idx in range(len(ordered_nodes) - 1):
            u_node = ordered_nodes[s_idx]
            v_node = ordered_nodes[s_idx + 1]
            from_name = depot.name if u_node == 0 else collection_points[u_node - 1].name
            to_name = depot.name if v_node == 0 else collection_points[v_node - 1].name
            svc_min = 0.0 if v_node == 0 else float(collection_points[v_node - 1].service_duration_min)

            segments.append({
                "from_name": from_name,
                "to_name": to_name,
                "distance_km": distances_km[u_node][v_node],
                "duration_min": durations_min[u_node][v_node],
                "service_duration_min": svc_min,
                "load_carried_kg": running_load_kg,
            })
            if v_node != 0:
                running_load_kg += float(collection_points[v_node - 1].waste_kg)

        fuel_res = estimate_route_fuel_and_cost(
            segments=segments,
            consumption_per_100km=vehicle.consumption_per_100km,
            capacity_kg=vehicle.capacity_kg,
            fuel_type=vehicle.fuel_type,
            fuel_price_per_unit=vehicle.fuel_price_per_unit,
            load_sensitivity_alpha=load_sensitivity_alpha,
            driver_hourly_cost=driver_hourly_cost,
        )

        em_res = calculate_route_emissions(
            fuel_consumed=fuel_res["fuel_consumed"],
            fuel_type=vehicle.fuel_type,
            emission_factor_per_unit=vehicle.emission_factor_per_unit,
            total_distance_km=fuel_res["total_distance_km"],
            stops_count=len(pt_indices),
        )

        geom_res = get_route_geometry(ordered_coords, force_fallback=force_fallback)

        route_waste = sum(float(collection_points[idx].waste_kg) for idx in pt_indices)
        utilization_pct = (route_waste / vehicle.capacity_kg * 100.0) if vehicle.capacity_kg > 0 else 0.0

        vr = VehicleRoute(
            route_plan=route_plan,
            plan_type=plan_type,
            vehicle_id=vehicle.id,
            vehicle_name_snapshot=vehicle.name,
            vehicle_reg_snapshot=vehicle.registration_number,
            fuel_type_snapshot=vehicle.fuel_type,
            capacity_kg_snapshot=vehicle.capacity_kg,
            route_color=color,
            total_distance_km=fuel_res["total_distance_km"],
            travel_time_min=fuel_res["travel_time_min"],
            service_time_min=fuel_res["service_time_min"],
            total_duration_min=fuel_res["total_duration_min"],
            total_waste_kg=route_waste,
            utilization_pct=utilization_pct,
            fuel_consumed=fuel_res["fuel_consumed"],
            fuel_unit=fuel_res["fuel_unit"],
            fuel_cost=fuel_res["fuel_cost"],
            operating_cost=fuel_res["operating_cost"],
            emissions_kg=em_res["emissions_kg"],
            is_electricity_emission=em_res["is_electricity_emission"],
            geometry_json=json.dumps(geom_res["coordinates"]),
            geometry_is_fallback=geom_res["is_fallback"],
            segment_details_json=json.dumps(fuel_res["segments"]),
        )
        db.session.add(vr)

        # Save RouteStops: depot start -> collection stops -> depot return
        db.session.add(
            RouteStop(
                vehicle_route=vr,
                stop_sequence=0,
                stop_type="depot_start",
                collection_point_id=None,
                location_name=depot.name,
                latitude=depot.latitude,
                longitude=depot.longitude,
                arrival_min=0.0,
                departure_min=0.0,
                waste_collected_kg=0.0,
                cumulative_load_kg=0.0,
                distance_from_prev_km=0.0,
                duration_from_prev_min=0.0,
            )
        )

        prev_node = 0
        for seq_i, (pt_idx, t_info) in enumerate(zip(pt_indices, timings), start=1):
            cp = collection_points[pt_idx]
            node = pt_idx + 1
            db.session.add(
                RouteStop(
                    vehicle_route=vr,
                    stop_sequence=seq_i,
                    stop_type="collection",
                    collection_point_id=cp.id,
                    location_name=cp.name,
                    latitude=cp.latitude,
                    longitude=cp.longitude,
                    arrival_min=t_info["arrival_min"],
                    departure_min=t_info["departure_min"],
                    waste_collected_kg=cp.waste_kg,
                    cumulative_load_kg=t_info["cumulative_load_kg"],
                    distance_from_prev_km=distances_km[prev_node][node],
                    duration_from_prev_min=durations_min[prev_node][node],
                )
            )
            prev_node = node

        return_dist = distances_km[prev_node][0]
        return_dur = durations_min[prev_node][0]
        end_arr = r_data.get("return_arrival_min", fuel_res["total_duration_min"])
        db.session.add(
            RouteStop(
                vehicle_route=vr,
                stop_sequence=len(pt_indices) + 1,
                stop_type="depot_end",
                collection_point_id=None,
                location_name=depot.name,
                latitude=depot.latitude,
                longitude=depot.longitude,
                arrival_min=end_arr,
                departure_min=end_arr,
                waste_collected_kg=0.0,
                cumulative_load_kg=route_waste,
                distance_from_prev_km=return_dist,
                duration_from_prev_min=return_dur,
            )
        )

        # Accumulate totals
        total_distance_km += fuel_res["total_distance_km"]
        total_travel_min += fuel_res["travel_time_min"]
        total_service_min += fuel_res["service_time_min"]
        total_duration_min += fuel_res["total_duration_min"]
        total_waste_kg += route_waste
        total_fuel_cost += fuel_res["fuel_cost"]
        total_operating_cost += fuel_res["operating_cost"]
        total_emissions_kg += em_res["emissions_kg"]
        tailpipe_emissions_kg += em_res["tailpipe_emissions_kg"]
        electricity_emissions_kg += em_res["electricity_emissions_kg"]
        assigned_points_count += len(pt_indices)

        ft = vehicle.fuel_type
        if ft not in fuel_breakdown:
            fuel_breakdown[ft] = {"units": 0.0, "unit_label": FUEL_UNIT_MAP[ft]["unit"], "cost": 0.0}
        fuel_breakdown[ft]["units"] = round(fuel_breakdown[ft]["units"] + fuel_res["fuel_consumed"], 2)
        fuel_breakdown[ft]["cost"] = round(fuel_breakdown[ft]["cost"] + fuel_res["fuel_cost"], 2)

    opt_res = OptimizationResult(
        route_plan=route_plan,
        plan_type=plan_type,
        feasible=plan_output["feasible"],
        status_message=plan_output["status_message"],
        total_distance_km=total_distance_km,
        total_travel_time_min=total_travel_min,
        total_service_time_min=total_service_min,
        total_duration_min=total_duration_min,
        total_waste_kg=total_waste_kg,
        fuel_breakdown_json=json.dumps(fuel_breakdown),
        total_fuel_cost=total_fuel_cost,
        total_operating_cost=total_operating_cost,
        total_emissions_kg=total_emissions_kg,
        tailpipe_emissions_kg=tailpipe_emissions_kg,
        electricity_emissions_kg=electricity_emissions_kg,
        assigned_points_count=assigned_points_count,
        unassigned_points_json=json.dumps(plan_output["unassigned"]),
        vehicles_used_count=len(plan_output["routes"]),
    )
    db.session.add(opt_res)
    return opt_res


def generate_and_save_route_plan(
    name: str,
    planning_date: date,
    depot,
    vehicles: list,
    collection_points: list,
    priority_mode: str = "balanced",
    user_id: int | None = None,
    force_fallback: bool = False,
) -> RoutePlan:
    """
    Full EcoFleet AI processing pipeline:
    Depot & Points -> Distance/Time Matrix (OSRM or labelled fallback)
    -> Baseline Nearest-Neighbor Plan -> OR-Tools Optimized Plan
    -> Route Geometry -> Segment Fuel & Cost -> Carbon Emissions -> DB Persistence.
    """
    if not depot:
        raise ValueError("A valid depot must be selected.")
    if not vehicles:
        raise ValueError("At least one active vehicle must be selected.")
    if not collection_points:
        raise ValueError("At least one collection point must be selected.")

    coords = [(depot.latitude, depot.longitude)] + [
        (cp.latitude, cp.longitude) for cp in collection_points
    ]
    matrix = get_distance_time_matrix(coords, force_fallback=force_fallback)
    distances_km = matrix["distances_km"]
    durations_min = matrix["durations_min"]
    routing_source = matrix["routing_source"]
    routing_warning = matrix.get("warning")

    load_alpha = float(get_setting("load_sensitivity_alpha", 0.25) or 0.25)
    driver_hourly_cost = float(get_setting("driver_hourly_cost", 180.0) or 180.0)
    time_limit_sec = int(get_setting("solver_time_limit_sec", 8) or 8)
    currency_symbol = str(get_setting("currency_symbol", "₹") or "₹")

    baseline_out = generate_baseline_plan(
        depot=depot,
        vehicles=vehicles,
        collection_points=collection_points,
        distances_km=distances_km,
        durations_min=durations_min,
    )

    optimized_out = optimize_routes_ortools(
        depot=depot,
        vehicles=vehicles,
        collection_points=collection_points,
        distances_km=distances_km,
        durations_min=durations_min,
        priority_mode=priority_mode,
        load_sensitivity_alpha=load_alpha,
        driver_hourly_cost=driver_hourly_cost,
        time_limit_sec=time_limit_sec,
    )

    # Snapshot assumptions & emission factors for auditability in reports
    efs = [ef.to_dict() for ef in EmissionFactor.query.all()]
    assumptions = {
        "currency_symbol": currency_symbol,
        "load_sensitivity_alpha": load_alpha,
        "driver_hourly_cost": driver_hourly_cost,
        "routing_source": routing_source,
        "no_live_traffic": "Travel times assume free-flow OSRM road speeds (or fallback average speed); no live traffic feed is used.",
        "emission_factors": efs,
        "vehicle_profiles": [
            {
                "name": v.name,
                "fuel_type": v.fuel_type,
                "capacity_kg": v.capacity_kg,
                "consumption_per_100km": v.consumption_per_100km,
                "fuel_price_per_unit": v.fuel_price_per_unit,
                "emission_factor_per_unit": v.emission_factor_per_unit,
            }
            for v in vehicles
        ],
    }

    plan_code = f"PLAN-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}"
    # Ensure uniqueness if created rapidly
    existing_count = RoutePlan.query.filter(RoutePlan.plan_code.like(f"{plan_code}%")).count()
    if existing_count:
        plan_code = f"{plan_code}-{existing_count + 1}"

    route_plan = RoutePlan(
        plan_code=plan_code,
        name=name.strip() or f"Route Plan {planning_date.isoformat()}",
        planning_date=planning_date,
        depot_id=depot.id,
        priority_mode=priority_mode,
        routing_source=routing_source,
        routing_warning=routing_warning,
        assumptions_json=json.dumps(assumptions),
        explanation_json=json.dumps(optimized_out.get("explanation", {})),
        created_by=user_id,
    )
    db.session.add(route_plan)

    _materialize_plan_variant(
        route_plan=route_plan,
        plan_type="baseline",
        plan_output=baseline_out,
        depot=depot,
        collection_points=collection_points,
        distances_km=distances_km,
        durations_min=durations_min,
        routing_source=routing_source,
        load_sensitivity_alpha=load_alpha,
        driver_hourly_cost=driver_hourly_cost,
    )

    _materialize_plan_variant(
        route_plan=route_plan,
        plan_type="optimized",
        plan_output=optimized_out,
        depot=depot,
        collection_points=collection_points,
        distances_km=distances_km,
        durations_min=durations_min,
        routing_source=routing_source,
        load_sensitivity_alpha=load_alpha,
        driver_hourly_cost=driver_hourly_cost,
    )

    db.session.commit()
    return route_plan


def compute_comparison_metrics(route_plan: RoutePlan) -> dict:
    """Compute absolute and percentage differences between baseline and optimized results."""
    res_map = {r.plan_type: r for r in route_plan.results}
    base = res_map.get("baseline")
    opt = res_map.get("optimized")
    if not base or not opt:
        return {}

    def diff_entry(base_val: float, opt_val: float, unit: str, label: str):
        abs_diff = opt_val - base_val
        pct_diff = ((opt_val - base_val) / base_val * 100.0) if base_val > 0 else 0.0
        savings = base_val - opt_val
        savings_pct = (savings / base_val * 100.0) if base_val > 0 else 0.0
        return {
            "label": label,
            "unit": unit,
            "baseline": round(base_val, 2),
            "optimized": round(opt_val, 2),
            "abs_change": round(abs_diff, 2),
            "pct_change": round(pct_diff, 1),
            "savings": round(savings, 2),
            "savings_pct": round(savings_pct, 1),
            "improved": opt_val <= base_val + 1e-6,
        }

    return {
        "distance": diff_entry(base.total_distance_km, opt.total_distance_km, "km", "Total Distance"),
        "travel_time": diff_entry(base.total_travel_time_min, opt.total_travel_time_min, "min", "Travel Time"),
        "total_duration": diff_entry(base.total_duration_min, opt.total_duration_min, "min", "Total Shift Time"),
        "fuel_cost": diff_entry(base.total_fuel_cost, opt.total_fuel_cost, "currency", "Estimated Fuel/Energy Cost"),
        "operating_cost": diff_entry(base.total_operating_cost, opt.total_operating_cost, "currency", "Total Operating Cost"),
        "emissions": diff_entry(base.total_emissions_kg, opt.total_emissions_kg, "kg CO2e", "Estimated Carbon Emissions"),
        "vehicles_used": diff_entry(float(base.vehicles_used_count), float(opt.vehicles_used_count), "vehicles", "Vehicles Deployed"),
    }

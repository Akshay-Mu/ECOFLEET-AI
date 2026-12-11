from ortools.constraint_solver import routing_enums_pb2, pywrapcp
from app.services.baseline import parse_hhmm_to_offset_min

PRIORITY_MODE_DESCRIPTIONS = {
    "balanced": "Balanced blend of road distance (35%), operating cost (35%), and CO2e emissions (30%).",
    "min_distance": "Minimizes total road network distance travelled across all vehicles.",
    "min_cost": "Minimizes total estimated operating cost (fuel/electricity + crew hourly overhead).",
    "min_fuel": "Minimizes fuel/energy expenditure and favours lower-consumption vehicles.",
    "min_emissions": "Minimizes estimated CO2e emissions, strongly favouring Electric/CNG/low-emission vehicles.",
    "min_time": "Minimizes total travel and route completion time.",
}

POINT_PRIORITY_PENALTY = {
    "Critical": 20_000_000,
    "High": 12_000_000,
    "Medium": 8_000_000,
    "Low": 5_000_000,
}


def optimize_routes_ortools(
    depot,
    vehicles: list,
    collection_points: list,
    distances_km: list[list[float]],
    durations_min: list[list[float]],
    priority_mode: str = "balanced",
    load_sensitivity_alpha: float = 0.25,
    driver_hourly_cost: float = 180.0,
    time_limit_sec: int = 8,
) -> dict:
    """
    Solve Capacitated Vehicle Routing Problem with Time Windows & Max Shift Hours
    using Google OR-Tools.

    Node 0 = Depot. Nodes 1..N = Collection Points.
    Returns route assignments, timings, unassigned diagnostics, and explainability notes.
    """
    if not vehicles or not collection_points:
        return {
            "feasible": False,
            "status_message": "At least one active vehicle and one collection point are required.",
            "routes": [],
            "unassigned": [],
            "explanation": {},
        }

    num_locations = 1 + len(collection_points)
    num_vehicles = len(vehicles)
    shift_start = depot.shift_start_time or "06:00"

    manager = pywrapcp.RoutingIndexManager(num_locations, num_vehicles, 0)
    routing = pywrapcp.RoutingModel(manager)

    # Precompute integer scaled matrices (meters / tenths of minute) for exact OR-Tools integer math
    service_mins = [0] + [int(round(cp.service_duration_min)) for cp in collection_points]
    demands = [0] + [int(round(cp.waste_kg)) for cp in collection_points]
    vehicle_caps = [max(1, int(round(v.capacity_kg))) for v in vehicles]
    vehicle_max_mins = [max(1, int(round(v.max_working_hours * 60.0))) for v in vehicles]

    # Midpoint load multiplier used to estimate per-arc fuel/emission impact during routing search
    mid_load_factor = 1.0 + 0.5 * max(0.0, float(load_sensitivity_alpha))

    # Vehicle-specific arc cost callbacks tailored to priority_mode
    cost_callback_indices = []
    for v_idx, v in enumerate(vehicles):
        def make_cost_cb(veh):
            def cost_cb(from_index, to_index):
                from_node = manager.IndexToNode(from_index)
                to_node = manager.IndexToNode(to_index)
                if from_node == to_node:
                    return 0
                dist_km = distances_km[from_node][to_node]
                dur_min = durations_min[from_node][to_node]
                svc = service_mins[from_node]

                # Estimated fuel/energy on this arc at midpoint load assumption
                est_fuel = (dist_km / 100.0) * veh.consumption_per_100km * mid_load_factor
                est_fuel_cost = est_fuel * veh.fuel_price_per_unit
                est_op_cost = est_fuel_cost + ((dur_min + svc) / 60.0) * driver_hourly_cost
                est_emissions = est_fuel * veh.emission_factor_per_unit

                if priority_mode == "min_distance":
                    val = dist_km * 100.0
                elif priority_mode == "min_cost":
                    val = est_op_cost * 10.0
                elif priority_mode == "min_fuel":
                    # Combine fuel cost and physical fuel quantity signal
                    val = (est_fuel_cost * 10.0) + (est_fuel * 50.0)
                elif priority_mode == "min_emissions":
                    # Strongly penalize CO2e kg, with small tie-break on distance
                    val = (est_emissions * 120.0) + (dist_km * 15.0)
                elif priority_mode == "min_time":
                    val = (dur_min + svc) * 50.0
                else:  # balanced
                    val = (dist_km * 35.0) + (est_op_cost * 3.5) + (est_emissions * 45.0)

                return max(1, int(round(val)))
            return cost_cb

        cb_idx = routing.RegisterTransitCallback(make_cost_cb(v))
        cost_callback_indices.append(cb_idx)
        routing.SetArcCostEvaluatorOfVehicle(cb_idx, v_idx)
        # Small fixed cost per deployed vehicle so unnecessary empty trips are avoided
        routing.SetFixedCostOfVehicle(150, v_idx)

    # 1. Capacity constraint
    def demand_callback(from_index):
        node = manager.IndexToNode(from_index)
        return demands[node]

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,             # null capacity slack
        vehicle_caps,  # vehicle maximum capacities
        True,          # start cumul to zero
        "Capacity",
    )

    # 2. Time & working-hours + optional time window constraint
    def time_callback(from_index, to_index):
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        travel = int(round(durations_min[from_node][to_node]))
        return travel + service_mins[from_node]

    time_cb_idx = routing.RegisterTransitCallback(time_callback)
    max_horizon = max(vehicle_max_mins) if vehicle_max_mins else 720
    routing.AddDimension(
        time_cb_idx,
        max_horizon,   # allow waiting before time window opens
        max_horizon,   # upper bound horizon
        False,         # don't force start cumul to zero (allows shift start alignment)
        "Time",
    )
    time_dimension = routing.GetDimensionOrDie("Time")

    for v_idx in range(num_vehicles):
        start_idx = routing.Start(v_idx)
        end_idx = routing.End(v_idx)
        time_dimension.CumulVar(start_idx).SetRange(0, 0)
        time_dimension.CumulVar(end_idx).SetRange(0, vehicle_max_mins[v_idx])
        routing.AddVariableMinimizedByFinalizer(time_dimension.CumulVar(end_idx))

    # Apply optional collection point time windows & allow disjunctions for infeasibility reporting
    point_tws = []
    for pt_idx, cp in enumerate(collection_points):
        node = pt_idx + 1
        index = manager.NodeToIndex(node)
        tw_s = parse_hhmm_to_offset_min(cp.time_window_start, shift_start)
        tw_e = parse_hhmm_to_offset_min(cp.time_window_end, shift_start)
        point_tws.append((tw_s, tw_e))

        if tw_s is not None or tw_e is not None:
            low = max(0, tw_s if tw_s is not None else 0)
            high = min(max_horizon, tw_e if tw_e is not None else max_horizon)
            if high >= low:
                time_dimension.CumulVar(index).SetRange(low, high)
            else:
                # Invalid inverted time window: leave range tight at low so diagnostic catches it
                time_dimension.CumulVar(index).SetRange(low, low)

        penalty = POINT_PRIORITY_PENALTY.get(cp.priority, 8_000_000)
        routing.AddDisjunction([index], penalty)

    # Search parameters
    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    search_params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    search_params.time_limit.seconds = max(2, int(time_limit_sec))

    solution = routing.SolveWithParameters(search_params)

    if not solution:
        return {
            "feasible": False,
            "status_message": "OR-Tools solver could not find a solution within constraints/time limit.",
            "routes": [],
            "unassigned": [
                {
                    "point_id": cp.id,
                    "point_code": cp.point_code,
                    "name": cp.name,
                    "waste_kg": cp.waste_kg,
                    "reason": "Solver returned no feasible solution under current constraints.",
                }
                for cp in collection_points
            ],
            "explanation": {
                "priority_mode": priority_mode,
                "priority_description": PRIORITY_MODE_DESCRIPTIONS.get(priority_mode, ""),
                "solver_status": "NO_SOLUTION",
            },
        }

    # Extract routes
    assigned_pt_set = set()
    routes = []
    for v_idx, v in enumerate(vehicles):
        index = routing.Start(v_idx)
        point_indices = []
        stop_timings = []
        cum_load = 0.0

        # Follow route
        index = solution.Value(routing.NextVar(index))
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            if node > 0:
                pt_idx = node - 1
                cp = collection_points[pt_idx]
                assigned_pt_set.add(pt_idx)
                arrival_min = float(solution.Value(time_dimension.CumulVar(index)))
                departure_min = arrival_min + float(cp.service_duration_min)
                cum_load += float(cp.waste_kg)
                point_indices.append(pt_idx)
                stop_timings.append({
                    "point_idx": pt_idx,
                    "arrival_min": round(arrival_min, 2),
                    "departure_min": round(departure_min, 2),
                    "cumulative_load_kg": round(cum_load, 2),
                })
            index = solution.Value(routing.NextVar(index))

        if point_indices:
            end_arrival = float(solution.Value(time_dimension.CumulVar(index)))
            routes.append({
                "vehicle": v,
                "point_indices": point_indices,
                "stop_timings": stop_timings,
                "return_arrival_min": round(end_arrival, 2),
            })

    # Identify and diagnose unassigned points
    unassigned = []
    max_cap = max((v.capacity_kg for v in vehicles), default=0.0)
    max_hrs = max((v.max_working_hours for v in vehicles), default=0.0)

    for pt_idx, cp in enumerate(collection_points):
        if pt_idx in assigned_pt_set:
            continue
        reasons = []
        node_idx = pt_idx + 1
        tw_s, tw_e = point_tws[pt_idx]
        if cp.waste_kg > max_cap:
            reasons.append(f"Waste ({cp.waste_kg:.0f} kg) exceeds largest selected vehicle capacity ({max_cap:.0f} kg)")
        elif tw_s is not None and tw_e is not None and tw_e < tw_s:
            reasons.append(f"Time window end ({cp.time_window_end}) is earlier than start ({cp.time_window_start})")
        elif tw_e is not None and durations_min[0][node_idx] > tw_e:
            reasons.append(f"Direct travel from depot ({durations_min[0][node_idx]:.0f} min) exceeds time window end ({cp.time_window_end})")
        else:
            round_trip = durations_min[0][node_idx] + cp.service_duration_min + durations_min[node_idx][0]
            if round_trip > max_hrs * 60.0:
                reasons.append(f"Round-trip + service ({round_trip:.0f} min) exceeds max shift ({max_hrs * 60:.0f} min)")
            else:
                reasons.append("Insufficient remaining fleet capacity or shift time across active vehicles")
        unassigned.append({
            "point_id": cp.id,
            "point_code": cp.point_code,
            "name": cp.name,
            "waste_kg": cp.waste_kg,
            "reason": "; ".join(reasons),
        })

    feasible = len(unassigned) == 0
    status_msg = (
        f"OR-Tools found an optimal/feasible assignment for all {len(collection_points)} collection points using {len(routes)} vehicle(s)."
        if feasible
        else f"OR-Tools assigned {len(assigned_pt_set)}/{len(collection_points)} points; {len(unassigned)} point(s) could not be assigned due to capacity, time-window, or working-hour limits."
    )

    explanation = {
        "priority_mode": priority_mode,
        "priority_description": PRIORITY_MODE_DESCRIPTIONS.get(priority_mode, ""),
        "solver_engine": "Google OR-Tools Capacitated VRP with Time Windows (Guided Local Search)",
        "solver_status": "SOLVED",
        "constraints_enforced": [
            "Each assigned collection point is visited exactly once.",
            "Every route starts and returns to the selected depot.",
            "Cumulative waste load per vehicle never exceeds vehicle capacity (kg).",
            "Total shift duration (travel + collection service + waiting) stays within each vehicle's max working hours.",
            "Configured collection point time windows are respected.",
        ],
        "vehicle_assignment_factors": [
            f"{v.name} ({v.fuel_type}): cap {v.capacity_kg:.0f} kg, rate {v.consumption_per_100km} {v.unit_info['consumption_unit']}, "
            f"EF {v.emission_factor_per_unit} kg CO2e/{v.unit_info['unit']}, max {v.max_working_hours}h"
            for v in vehicles
        ],
        "vehicles_deployed": len(routes),
        "vehicles_available": len(vehicles),
    }

    return {
        "feasible": feasible,
        "status_message": status_msg,
        "routes": routes,
        "unassigned": unassigned,
        "explanation": explanation,
    }

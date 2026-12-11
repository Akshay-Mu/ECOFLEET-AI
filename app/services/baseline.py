from datetime import datetime


def parse_hhmm_to_offset_min(hhmm: str | None, shift_start_hhmm: str = "06:00") -> int | None:
    """Convert 'HH:MM' to integer minutes relative to shift_start_hhmm."""
    if not hhmm or not hhmm.strip():
        return None
    try:
        t = datetime.strptime(hhmm.strip(), "%H:%M")
        s = datetime.strptime((shift_start_hhmm or "06:00").strip(), "%H:%M")
        diff = int((t - s).total_seconds() // 60)
        if diff < 0:
            diff += 24 * 60
        return diff
    except ValueError:
        return None


def generate_baseline_plan(
    depot,
    vehicles: list,
    collection_points: list,
    distances_km: list[list[float]],
    durations_min: list[list[float]],
) -> dict:
    """
    Generate a simple, explainable feasible baseline route plan using
    greedy Nearest-Neighbor assignment while respecting vehicle capacity,
    maximum working hours, service duration, and optional time windows.

    Node 0 in distances_km / durations_min is the depot.
    Nodes 1..N correspond to collection_points[0..N-1].
    """
    unvisited = set(range(len(collection_points)))
    routes = []

    shift_start = depot.shift_start_time or "06:00"
    point_tws = []
    for cp in collection_points:
        tw_s = parse_hhmm_to_offset_min(cp.time_window_start, shift_start)
        tw_e = parse_hhmm_to_offset_min(cp.time_window_end, shift_start)
        point_tws.append((tw_s, tw_e))

    for v in vehicles:
        if not unvisited:
            break

        max_time_min = float(v.max_working_hours) * 60.0
        cap_kg = float(v.capacity_kg)
        current_node = 0  # depot
        current_time = 0.0
        current_load = 0.0
        assigned_indices = []
        stop_timings = []

        while unvisited:
            best_pt_idx = None
            best_dist = float("inf")
            best_arrival = 0.0
            best_departure = 0.0

            for pt_idx in sorted(unvisited):
                cp = collection_points[pt_idx]
                node_idx = pt_idx + 1

                # Capacity constraint
                if current_load + cp.waste_kg > cap_kg + 1e-6:
                    continue

                travel_min = durations_min[current_node][node_idx]
                arrival = current_time + travel_min
                tw_s, tw_e = point_tws[pt_idx]
                if tw_s is not None and arrival < tw_s:
                    arrival = float(tw_s)
                if tw_e is not None and arrival > tw_e + 1e-6:
                    continue

                departure = arrival + float(cp.service_duration_min)
                return_min = durations_min[node_idx][0]
                if departure + return_min > max_time_min + 1e-6:
                    continue

                dist = distances_km[current_node][node_idx]
                if dist < best_dist:
                    best_dist = dist
                    best_pt_idx = pt_idx
                    best_arrival = arrival
                    best_departure = departure

            if best_pt_idx is None:
                break

            cp = collection_points[best_pt_idx]
            node_idx = best_pt_idx + 1
            unvisited.remove(best_pt_idx)
            assigned_indices.append(best_pt_idx)
            current_load += float(cp.waste_kg)
            current_time = best_departure
            stop_timings.append({
                "point_idx": best_pt_idx,
                "arrival_min": round(best_arrival, 2),
                "departure_min": round(best_departure, 2),
                "cumulative_load_kg": round(current_load, 2),
            })
            current_node = node_idx

        if assigned_indices:
            return_travel = durations_min[current_node][0]
            routes.append({
                "vehicle": v,
                "point_indices": assigned_indices,
                "stop_timings": stop_timings,
                "return_arrival_min": round(current_time + return_travel, 2),
            })

    # Diagnose any unassigned points
    unassigned = []
    max_cap = max((v.capacity_kg for v in vehicles), default=0.0)
    max_hrs = max((v.max_working_hours for v in vehicles), default=0.0)
    for pt_idx in sorted(unvisited):
        cp = collection_points[pt_idx]
        reasons = []
        if cp.waste_kg > max_cap:
            reasons.append(f"Waste ({cp.waste_kg:.0f} kg) exceeds largest selected vehicle capacity ({max_cap:.0f} kg)")
        else:
            tw_s, tw_e = point_tws[pt_idx]
            node_idx = pt_idx + 1
            round_trip_min = durations_min[0][node_idx] + cp.service_duration_min + durations_min[node_idx][0]
            if round_trip_min > max_hrs * 60.0:
                reasons.append(f"Round-trip + service ({round_trip_min:.0f} min) exceeds max vehicle shift ({max_hrs * 60:.0f} min)")
            elif tw_e is not None and durations_min[0][node_idx] > tw_e:
                reasons.append(f"Earliest travel from depot ({durations_min[0][node_idx]:.0f} min) misses time window end ({cp.time_window_end})")
            else:
                reasons.append("Remaining fleet capacity or shift working hours exhausted in nearest-neighbor sequence")
        unassigned.append({
            "point_id": cp.id,
            "point_code": cp.point_code,
            "name": cp.name,
            "waste_kg": cp.waste_kg,
            "reason": "; ".join(reasons),
        })

    feasible = len(unassigned) == 0
    status_msg = (
        "All selected collection points assigned in feasible nearest-neighbor baseline."
        if feasible
        else f"Baseline assigned {len(collection_points) - len(unassigned)}/{len(collection_points)} points; {len(unassigned)} unassigned due to constraints."
    )

    return {
        "feasible": feasible,
        "status_message": status_msg,
        "routes": routes,
        "unassigned": unassigned,
    }

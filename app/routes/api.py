import csv
import io
import re
from datetime import date, datetime
import pandas as pd
from flask import Blueprint, request, jsonify, Response
from flask_login import login_required, current_user
from sqlalchemy.exc import IntegrityError
from app.extensions import db
from app.models import (
    Depot,
    Vehicle,
    CollectionPoint,
    RoutePlan,
    EmissionFactor,
    AppSetting,
    FUEL_UNIT_MAP,
)
from app.services.geocoding import geocode_address, reverse_geocode
from app.services.planner import generate_and_save_route_plan, compute_comparison_metrics
from app.services.reports import generate_plan_csv, generate_plan_pdf
from app.services.seed import reset_demo_data, get_all_settings_dict

api_bp = Blueprint("api", __name__, url_prefix="/api")

VALID_FUEL_TYPES = {"Diesel", "Petrol", "CNG", "Electric"}
VALID_PRIORITIES = {"Low", "Medium", "High", "Critical"}
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _validate_hhmm(val: str | None) -> str | None:
    if val is None or str(val).strip() == "":
        return None
    s = str(val).strip()
    if not HHMM_RE.match(s):
        raise ValueError(f"Invalid time format '{s}'. Expected HH:MM (24-hour).")
    return s


def _validate_coords(lat, lng):
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        raise ValueError("Latitude and longitude must be valid numbers.")
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError("Latitude must be between -90 and 90.")
    if not (-180.0 <= lng_f <= 180.0):
        raise ValueError("Longitude must be between -180 and 180.")
    return lat_f, lng_f


# ---------------- Dashboard Summary ----------------

@api_bp.route("/dashboard", methods=["GET"])
@login_required
def api_dashboard():
    plan_id = request.args.get("plan_id", type=int)
    plan = RoutePlan.query.get(plan_id) if plan_id else RoutePlan.query.order_by(
        RoutePlan.created_at.desc(), RoutePlan.id.desc()
    ).first()

    vehicles = Vehicle.query.order_by(Vehicle.vehicle_code).all()
    points_count = CollectionPoint.query.count()
    settings = get_all_settings_dict()

    payload = {
        "total_vehicles": len(vehicles),
        "active_vehicles": sum(1 for v in vehicles if v.is_active),
        "total_collection_points": points_count,
        "currency_symbol": settings.get("currency_symbol", "₹"),
        "vehicles": [v.to_dict() for v in vehicles],
        "latest_plan": plan.to_dict(include_routes=True) if plan else None,
        "comparison": compute_comparison_metrics(plan) if plan else {},
    }
    return jsonify(payload)


# ---------------- Vehicles CRUD ----------------

@api_bp.route("/vehicles", methods=["GET"])
@login_required
def list_vehicles():
    vehicles = Vehicle.query.order_by(Vehicle.vehicle_code).all()
    return jsonify([v.to_dict() for v in vehicles])


def _parse_vehicle_payload(data: dict, existing: Vehicle | None = None) -> dict:
    name = (data.get("name") or "").strip()
    reg = (data.get("registration_number") or "").strip().upper()
    vtype = (data.get("vehicle_type") or "").strip()
    ftype = (data.get("fuel_type") or "").strip()
    code = (data.get("vehicle_code") or "").strip().upper()

    if not name or not reg or not vtype:
        raise ValueError("Vehicle name, registration number, and vehicle type are required.")
    if ftype not in VALID_FUEL_TYPES:
        raise ValueError(f"Fuel type must be one of: {', '.join(sorted(VALID_FUEL_TYPES))}.")

    try:
        capacity = float(data.get("capacity_kg"))
        consumption = float(data.get("consumption_per_100km"))
        price = float(data.get("fuel_price_per_unit"))
        ef = float(data.get("emission_factor_per_unit"))
        max_hours = float(data.get("max_working_hours"))
    except (TypeError, ValueError):
        raise ValueError("Capacity, consumption, price, emission factor, and max working hours must be numeric.")

    if capacity <= 0:
        raise ValueError("Load capacity must be greater than 0 kg.")
    if consumption <= 0:
        raise ValueError("Fuel/energy consumption per 100 km must be greater than 0.")
    if price < 0:
        raise ValueError("Fuel/electricity price cannot be negative.")
    if ef < 0:
        raise ValueError("Emission factor cannot be negative.")
    if max_hours <= 0 or max_hours > 24:
        raise ValueError("Maximum working hours must be between 0.5 and 24 hours.")

    if not code:
        if existing:
            code = existing.vehicle_code
        else:
            code = f"VEH-{Vehicle.query.count() + 1:03d}"
            while Vehicle.query.filter_by(vehicle_code=code).first():
                num = int(code.split("-")[1]) + 1
                code = f"VEH-{num:03d}"

    is_active = bool(data.get("is_active", True))
    return {
        "vehicle_code": code,
        "name": name,
        "registration_number": reg,
        "vehicle_type": vtype,
        "fuel_type": ftype,
        "capacity_kg": capacity,
        "consumption_per_100km": consumption,
        "fuel_price_per_unit": price,
        "emission_factor_per_unit": ef,
        "max_working_hours": max_hours,
        "is_active": is_active,
        "is_demo": False,
    }


@api_bp.route("/vehicles", methods=["POST"])
@login_required
def create_vehicle():
    data = request.get_json(silent=True) or {}
    try:
        parsed = _parse_vehicle_payload(data)
        v = Vehicle(**parsed)
        db.session.add(v)
        db.session.commit()
        return jsonify({"ok": True, "vehicle": v.to_dict()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify({"ok": False, "error": "Vehicle code or registration number already exists."}), 409


@api_bp.route("/vehicles/<int:vehicle_id>", methods=["PUT"])
@login_required
def update_vehicle(vehicle_id):
    v = Vehicle.query.get_or_404(vehicle_id)
    data = request.get_json(silent=True) or {}
    try:
        parsed = _parse_vehicle_payload(data, existing=v)
        for k, val in parsed.items():
            setattr(v, k, val)
        db.session.commit()
        return jsonify({"ok": True, "vehicle": v.to_dict()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify({"ok": False, "error": "Vehicle code or registration number already exists."}), 409


@api_bp.route("/vehicles/<int:vehicle_id>/toggle", methods=["POST"])
@login_required
def toggle_vehicle(vehicle_id):
    v = Vehicle.query.get_or_404(vehicle_id)
    v.is_active = not v.is_active
    db.session.commit()
    return jsonify({"ok": True, "vehicle": v.to_dict()})


@api_bp.route("/vehicles/<int:vehicle_id>", methods=["DELETE"])
@login_required
def delete_vehicle(vehicle_id):
    v = Vehicle.query.get_or_404(vehicle_id)
    try:
        db.session.delete(v)
        db.session.commit()
        return jsonify({"ok": True})
    except IntegrityError:
        db.session.rollback()
        return jsonify({"ok": False, "error": "Cannot delete a vehicle referenced by existing route plans. Deactivate it or delete those plans first."}), 409


# ---------------- Collection Points CRUD & CSV ----------------

@api_bp.route("/collection-points", methods=["GET"])
@login_required
def list_collection_points():
    q = (request.args.get("q") or "").strip().lower()
    prio = (request.args.get("priority") or "").strip()
    query = CollectionPoint.query
    if prio and prio in VALID_PRIORITIES:
        query = query.filter_by(priority=prio)
    points = query.order_by(CollectionPoint.point_code).all()
    if q:
        points = [
            p for p in points
            if q in p.name.lower() or q in p.address.lower() or q in p.point_code.lower()
        ]
    return jsonify([p.to_dict() for p in points])


def _parse_point_payload(data: dict, existing: CollectionPoint | None = None) -> dict:
    name = (data.get("name") or "").strip()
    address = (data.get("address") or "").strip()
    if not name:
        raise ValueError("Location name is required.")
    if not address:
        address = name

    lat, lng = _validate_coords(data.get("latitude"), data.get("longitude"))

    try:
        waste_kg = float(data.get("waste_kg"))
        service_min = int(float(data.get("service_duration_min", 10)))
    except (TypeError, ValueError):
        raise ValueError("Waste quantity and service duration must be valid numbers.")

    if waste_kg <= 0:
        raise ValueError("Estimated waste quantity must be greater than 0 kg.")
    if service_min < 0 or service_min > 240:
        raise ValueError("Service duration must be between 0 and 240 minutes.")

    priority = (data.get("priority") or "Medium").strip()
    if priority not in VALID_PRIORITIES:
        priority = "Medium"

    tw_s = _validate_hhmm(data.get("time_window_start"))
    tw_e = _validate_hhmm(data.get("time_window_end"))
    if tw_s and tw_e and tw_e < tw_s:
        raise ValueError("Time window end must not be earlier than time window start.")

    code = (data.get("point_code") or "").strip().upper()
    if not code:
        if existing:
            code = existing.point_code
        else:
            code = f"CP-{CollectionPoint.query.count() + 1:03d}"
            while CollectionPoint.query.filter_by(point_code=code).first():
                num = int(code.split("-")[1]) + 1
                code = f"CP-{num:03d}"

    return {
        "point_code": code,
        "name": name,
        "address": address,
        "latitude": lat,
        "longitude": lng,
        "waste_kg": waste_kg,
        "service_duration_min": service_min,
        "priority": priority,
        "time_window_start": tw_s,
        "time_window_end": tw_e,
        "is_demo": False,
    }


@api_bp.route("/collection-points", methods=["POST"])
@login_required
def create_collection_point():
    data = request.get_json(silent=True) or {}
    try:
        parsed = _parse_point_payload(data)
        cp = CollectionPoint(**parsed)
        db.session.add(cp)
        db.session.commit()
        return jsonify({"ok": True, "point": cp.to_dict()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify({"ok": False, "error": "Collection point code already exists."}), 409


@api_bp.route("/collection-points/<int:point_id>", methods=["PUT"])
@login_required
def update_collection_point(point_id):
    cp = CollectionPoint.query.get_or_404(point_id)
    data = request.get_json(silent=True) or {}
    try:
        parsed = _parse_point_payload(data, existing=cp)
        for k, val in parsed.items():
            setattr(cp, k, val)
        db.session.commit()
        return jsonify({"ok": True, "point": cp.to_dict()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify({"ok": False, "error": "Collection point code already exists."}), 409


@api_bp.route("/collection-points/<int:point_id>", methods=["DELETE"])
@login_required
def delete_collection_point(point_id):
    cp = CollectionPoint.query.get_or_404(point_id)
    db.session.delete(cp)
    db.session.commit()
    return jsonify({"ok": True})


@api_bp.route("/collection-points/export-csv", methods=["GET"])
@login_required
def export_collection_points_csv():
    points = CollectionPoint.query.order_by(CollectionPoint.point_code).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "point_code", "name", "address", "latitude", "longitude",
        "waste_kg", "service_duration_min", "priority", "time_window_start", "time_window_end"
    ])
    for p in points:
        writer.writerow([
            p.point_code, p.name, p.address, p.latitude, p.longitude,
            p.waste_kg, p.service_duration_min, p.priority,
            p.time_window_start or "", p.time_window_end or ""
        ])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=ecofleet_collection_points.csv"},
    )


@api_bp.route("/collection-points/import-csv", methods=["POST"])
@login_required
def import_collection_points_csv():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"ok": False, "error": "Please upload a CSV file."}), 400

    try:
        df = pd.read_csv(file)
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Could not parse CSV file: {exc}"}), 400

    required_cols = {"name", "latitude", "longitude", "waste_kg"}
    cols_lower = {c.strip().lower(): c for c in df.columns}
    if not required_cols.issubset(cols_lower.keys()):
        return jsonify({
            "ok": False,
            "error": f"CSV must include columns: {', '.join(sorted(required_cols))}."
        }), 400

    imported = 0
    errors = []
    for idx, row in df.iterrows():
        row_dict = {k.strip().lower(): (None if pd.isna(v) else v) for k, v in row.items()}
        try:
            parsed = _parse_point_payload(row_dict)
            db.session.add(CollectionPoint(**parsed))
            db.session.flush()
            imported += 1
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            errors.append(f"Row {idx + 2}: {exc}")

    db.session.commit()
    return jsonify({"ok": True, "imported": imported, "errors": errors})


# ---------------- Depots CRUD ----------------

@api_bp.route("/depots", methods=["GET"])
@login_required
def list_depots():
    depots = Depot.query.order_by(Depot.is_default.desc(), Depot.id.asc()).all()
    return jsonify([d.to_dict() for d in depots])


@api_bp.route("/depots", methods=["POST"])
@login_required
def create_depot():
    data = request.get_json(silent=True) or {}
    try:
        name = (data.get("name") or "").strip()
        address = (data.get("address") or "").strip()
        if not name or not address:
            raise ValueError("Depot name and address are required.")
        lat, lng = _validate_coords(data.get("latitude"), data.get("longitude"))
        shift_start = _validate_hhmm(data.get("shift_start_time") or "06:00") or "06:00"
        is_default = bool(data.get("is_default", True))

        if is_default:
            Depot.query.update({"is_default": False})

        depot = Depot(
            name=name,
            address=address,
            latitude=lat,
            longitude=lng,
            shift_start_time=shift_start,
            is_default=is_default,
            is_demo=False,
        )
        db.session.add(depot)
        db.session.commit()
        return jsonify({"ok": True, "depot": depot.to_dict()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_bp.route("/depots/<int:depot_id>", methods=["PUT"])
@login_required
def update_depot(depot_id):
    depot = Depot.query.get_or_404(depot_id)
    data = request.get_json(silent=True) or {}
    try:
        name = (data.get("name") or "").strip()
        address = (data.get("address") or "").strip()
        if not name or not address:
            raise ValueError("Depot name and address are required.")
        lat, lng = _validate_coords(data.get("latitude"), data.get("longitude"))
        shift_start = _validate_hhmm(data.get("shift_start_time") or "06:00") or "06:00"
        is_default = bool(data.get("is_default", depot.is_default))

        if is_default:
            Depot.query.filter(Depot.id != depot.id).update({"is_default": False})

        depot.name = name
        depot.address = address
        depot.latitude = lat
        depot.longitude = lng
        depot.shift_start_time = shift_start
        depot.is_default = is_default
        depot.is_demo = False
        db.session.commit()
        return jsonify({"ok": True, "depot": depot.to_dict()})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_bp.route("/depots/<int:depot_id>/set-default", methods=["POST"])
@login_required
def set_default_depot(depot_id):
    depot = Depot.query.get_or_404(depot_id)
    Depot.query.update({"is_default": False})
    depot.is_default = True
    db.session.commit()
    return jsonify({"ok": True, "depot": depot.to_dict()})


@api_bp.route("/depots/<int:depot_id>", methods=["DELETE"])
@login_required
def delete_depot(depot_id):
    if Depot.query.count() <= 1:
        return jsonify({"ok": False, "error": "At least one depot must remain in the system."}), 400
    depot = Depot.query.get_or_404(depot_id)
    try:
        db.session.delete(depot)
        db.session.commit()
        if not Depot.query.filter_by(is_default=True).first():
            first = Depot.query.first()
            if first:
                first.is_default = True
                db.session.commit()
        return jsonify({"ok": True})
    except IntegrityError:
        db.session.rollback()
        return jsonify({"ok": False, "error": "Cannot delete a depot referenced by saved route plans."}), 409


# ---------------- Geocoding ----------------

@api_bp.route("/geocode", methods=["GET"])
@login_required
def api_geocode():
    q = request.args.get("q", "")
    return jsonify(geocode_address(q))


@api_bp.route("/reverse-geocode", methods=["GET"])
@login_required
def api_reverse_geocode():
    lat = request.args.get("lat")
    lng = request.args.get("lng")
    return jsonify(reverse_geocode(lat, lng))


# ---------------- Route Planning & Optimization ----------------

@api_bp.route("/optimize", methods=["POST"])
@login_required
def api_optimize():
    data = request.get_json(silent=True) or {}
    depot_id = data.get("depot_id")
    vehicle_ids = data.get("vehicle_ids") or []
    point_ids = data.get("point_ids") or []
    plan_name = (data.get("name") or "").strip()
    priority_mode = (data.get("priority_mode") or "balanced").strip()
    force_fallback = bool(data.get("force_fallback", False))

    date_str = data.get("planning_date")
    try:
        planning_dt = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else date.today()
    except ValueError:
        return jsonify({"ok": False, "error": "Invalid planning date format (expected YYYY-MM-DD)."}), 400

    depot = Depot.query.get(depot_id) if depot_id else (Depot.query.filter_by(is_default=True).first() or Depot.query.first())
    if not depot:
        return jsonify({"ok": False, "error": "Selected depot not found."}), 404

    if not vehicle_ids:
        return jsonify({"ok": False, "error": "Please select at least one available vehicle."}), 400
    vehicles = Vehicle.query.filter(Vehicle.id.in_(vehicle_ids), Vehicle.is_active.is_(True)).all()
    if not vehicles:
        return jsonify({"ok": False, "error": "No active vehicles matched your selection."}), 400

    if not point_ids:
        return jsonify({"ok": False, "error": "Please select at least one collection point."}), 400
    points = CollectionPoint.query.filter(CollectionPoint.id.in_(point_ids)).all()
    if not points:
        return jsonify({"ok": False, "error": "No valid collection points matched your selection."}), 400

    try:
        route_plan = generate_and_save_route_plan(
            name=plan_name or f"Municipal Route Plan ({planning_dt.isoformat()})",
            planning_date=planning_dt,
            depot=depot,
            vehicles=vehicles,
            collection_points=points,
            priority_mode=priority_mode,
            user_id=current_user.id,
            force_fallback=force_fallback,
        )
        return jsonify({
            "ok": True,
            "plan": route_plan.to_dict(include_routes=True),
            "comparison": compute_comparison_metrics(route_plan),
        }), 201
    except Exception as exc:
        db.session.rollback()
        return jsonify({"ok": False, "error": f"Optimization failed: {exc}"}), 500


@api_bp.route("/plans", methods=["GET"])
@login_required
def list_plans():
    plans = RoutePlan.query.order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc()).all()
    return jsonify([p.to_dict(include_routes=False) for p in plans])


@api_bp.route("/plans/<int:plan_id>", methods=["GET"])
@login_required
def get_plan(plan_id):
    plan = RoutePlan.query.get_or_404(plan_id)
    return jsonify({
        "ok": True,
        "plan": plan.to_dict(include_routes=True),
        "comparison": compute_comparison_metrics(plan),
    })


@api_bp.route("/plans/<int:plan_id>", methods=["DELETE"])
@login_required
def delete_plan(plan_id):
    plan = RoutePlan.query.get_or_404(plan_id)
    db.session.delete(plan)
    db.session.commit()
    return jsonify({"ok": True})


@api_bp.route("/plans/<int:plan_id>/export-csv", methods=["GET"])
@login_required
def export_plan_csv_route(plan_id):
    plan = RoutePlan.query.get_or_404(plan_id)
    csv_text = generate_plan_csv(plan)
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={plan.plan_code}.csv"},
    )


@api_bp.route("/plans/<int:plan_id>/export-pdf", methods=["GET"])
@login_required
def export_plan_pdf_route(plan_id):
    plan = RoutePlan.query.get_or_404(plan_id)
    pdf_bytes = generate_plan_pdf(plan)
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={plan.plan_code}.pdf"},
    )


# ---------------- Emission Factors & Settings ----------------

@api_bp.route("/emission-factors", methods=["GET"])
@login_required
def get_emission_factors():
    factors = EmissionFactor.query.order_by(EmissionFactor.id).all()
    return jsonify([f.to_dict() for f in factors])


@api_bp.route("/emission-factors", methods=["PUT"])
@login_required
def update_emission_factors():
    data = request.get_json(silent=True) or {}
    items = data.get("factors") or []
    sync_vehicles = bool(data.get("sync_vehicles", True))

    for item in items:
        ef = EmissionFactor.query.filter_by(fuel_type=item.get("fuel_type")).first()
        if not ef:
            continue
        try:
            val = float(item.get("factor_kg_co2e_per_unit"))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": f"Invalid factor for {ef.fuel_type}."}), 400
        if val < 0:
            return jsonify({"ok": False, "error": f"Emission factor for {ef.fuel_type} cannot be negative."}), 400
        ef.factor_kg_co2e_per_unit = val
        if item.get("source_reference"):
            ef.source_reference = str(item["source_reference"]).strip()
        if sync_vehicles:
            Vehicle.query.filter_by(fuel_type=ef.fuel_type).update({"emission_factor_per_unit": val})

    db.session.commit()
    return jsonify({"ok": True, "factors": [f.to_dict() for f in EmissionFactor.query.all()]})


@api_bp.route("/settings", methods=["GET"])
@login_required
def get_settings_api():
    return jsonify([s.to_dict() for s in AppSetting.query.order_by(AppSetting.category, AppSetting.key).all()])


@api_bp.route("/settings", methods=["PUT"])
@login_required
def update_settings_api():
    data = request.get_json(silent=True) or {}
    updates = data.get("settings") or {}
    sync_prices = bool(data.get("sync_vehicle_prices", False))

    for key, val in updates.items():
        setting = db.session.get(AppSetting, key)
        if not setting:
            continue
        if setting.value_type in ("float", "int"):
            try:
                num = float(val)
                if num < 0 and key != "map_center_lat" and key != "map_center_lng":
                    return jsonify({"ok": False, "error": f"{setting.label} cannot be negative."}), 400
                setting.value = str(int(num) if setting.value_type == "int" else num)
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": f"Invalid numeric value for {setting.label}."}), 400
        else:
            setting.value = str(val).strip()

    if sync_prices:
        price_map = {
            "Diesel": "diesel_price",
            "Petrol": "petrol_price",
            "CNG": "cng_price",
            "Electric": "electricity_price",
        }
        for ftype, skey in price_map.items():
            if skey in updates:
                Vehicle.query.filter_by(fuel_type=ftype).update({"fuel_price_per_unit": float(updates[skey])})

    db.session.commit()
    return jsonify({"ok": True})


@api_bp.route("/demo/reset", methods=["POST"])
@login_required
def api_reset_demo():
    try:
        reset_demo_data()
        return jsonify({"ok": True, "message": "Demonstration dataset has been restored."})
    except Exception as exc:
        db.session.rollback()
        return jsonify({"ok": False, "error": f"Reset failed: {exc}"}), 500

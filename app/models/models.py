from datetime import datetime, date
import json
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db


FUEL_UNIT_MAP = {
    "Diesel": {"unit": "L", "consumption_unit": "L/100 km", "price_unit": "per L"},
    "Petrol": {"unit": "L", "consumption_unit": "L/100 km", "price_unit": "per L"},
    "CNG": {"unit": "kg", "consumption_unit": "kg/100 km", "price_unit": "per kg"},
    "Electric": {"unit": "kWh", "consumption_unit": "kWh/100 km", "price_unit": "per kWh"},
}

ROUTE_COLORS = [
    "#10b981",  # Emerald
    "#2563eb",  # Blue
    "#f59e0b",  # Amber
    "#8b5cf6",  # Violet
    "#ef4444",  # Red
    "#06b6d4",  # Cyan
    "#ec4899",  # Pink
    "#14b8a6",  # Teal
]


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False, default="Fleet Administrator")
    role = db.Column(db.String(32), nullable=False, default="admin")
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Depot(db.Model):
    __tablename__ = "depots"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    shift_start_time = db.Column(db.String(5), nullable=False, default="06:00")
    is_default = db.Column(db.Boolean, default=True, nullable=False)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    route_plans = db.relationship("RoutePlan", back_populates="depot", lazy="dynamic")

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "address": self.address,
            "latitude": round(self.latitude, 6),
            "longitude": round(self.longitude, 6),
            "shift_start_time": self.shift_start_time,
            "is_default": self.is_default,
            "is_demo": self.is_demo,
        }


class Vehicle(db.Model):
    __tablename__ = "vehicles"

    id = db.Column(db.Integer, primary_key=True)
    vehicle_code = db.Column(db.String(32), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    registration_number = db.Column(db.String(40), unique=True, nullable=False)
    vehicle_type = db.Column(db.String(64), nullable=False)
    fuel_type = db.Column(db.String(32), nullable=False)  # Diesel, Petrol, CNG, Electric
    capacity_kg = db.Column(db.Float, nullable=False)
    consumption_per_100km = db.Column(db.Float, nullable=False)
    fuel_price_per_unit = db.Column(db.Float, nullable=False)
    emission_factor_per_unit = db.Column(db.Float, nullable=False)
    max_working_hours = db.Column(db.Float, nullable=False, default=8.0)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def unit_info(self):
        return FUEL_UNIT_MAP.get(self.fuel_type, FUEL_UNIT_MAP["Diesel"])

    def to_dict(self):
        u = self.unit_info
        return {
            "id": self.id,
            "vehicle_code": self.vehicle_code,
            "name": self.name,
            "registration_number": self.registration_number,
            "vehicle_type": self.vehicle_type,
            "fuel_type": self.fuel_type,
            "capacity_kg": self.capacity_kg,
            "consumption_per_100km": self.consumption_per_100km,
            "consumption_unit": u["consumption_unit"],
            "fuel_unit": u["unit"],
            "fuel_price_per_unit": self.fuel_price_per_unit,
            "price_unit": u["price_unit"],
            "emission_factor_per_unit": self.emission_factor_per_unit,
            "max_working_hours": self.max_working_hours,
            "is_active": self.is_active,
            "is_demo": self.is_demo,
        }


class CollectionPoint(db.Model):
    __tablename__ = "collection_points"

    id = db.Column(db.Integer, primary_key=True)
    point_code = db.Column(db.String(32), unique=True, nullable=False)
    name = db.Column(db.String(140), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    waste_kg = db.Column(db.Float, nullable=False)
    service_duration_min = db.Column(db.Integer, nullable=False, default=10)
    priority = db.Column(db.String(20), nullable=False, default="Medium")  # Low, Medium, High, Critical
    time_window_start = db.Column(db.String(5), nullable=True)  # e.g. "07:00"
    time_window_end = db.Column(db.String(5), nullable=True)    # e.g. "12:00"
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "point_code": self.point_code,
            "name": self.name,
            "address": self.address,
            "latitude": round(self.latitude, 6),
            "longitude": round(self.longitude, 6),
            "waste_kg": self.waste_kg,
            "service_duration_min": self.service_duration_min,
            "priority": self.priority,
            "time_window_start": self.time_window_start or "",
            "time_window_end": self.time_window_end or "",
            "is_demo": self.is_demo,
        }


class RoutePlan(db.Model):
    __tablename__ = "route_plans"

    id = db.Column(db.Integer, primary_key=True)
    plan_code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(160), nullable=False)
    planning_date = db.Column(db.Date, nullable=False, default=date.today)
    depot_id = db.Column(db.Integer, db.ForeignKey("depots.id"), nullable=False)
    priority_mode = db.Column(db.String(40), nullable=False, default="balanced")
    routing_source = db.Column(db.String(40), nullable=False, default="osrm")
    routing_warning = db.Column(db.Text, nullable=True)
    assumptions_json = db.Column(db.Text, nullable=False, default="{}")
    explanation_json = db.Column(db.Text, nullable=False, default="{}")
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    depot = db.relationship("Depot", back_populates="route_plans")
    results = db.relationship(
        "OptimizationResult", back_populates="route_plan", cascade="all, delete-orphan"
    )
    vehicle_routes = db.relationship(
        "VehicleRoute", back_populates="route_plan", cascade="all, delete-orphan"
    )

    def get_assumptions(self):
        return json.loads(self.assumptions_json or "{}")

    def get_explanation(self):
        return json.loads(self.explanation_json or "{}")

    def to_dict(self, include_routes=False):
        results_map = {r.plan_type: r.to_dict() for r in self.results}
        data = {
            "id": self.id,
            "plan_code": self.plan_code,
            "name": self.name,
            "planning_date": self.planning_date.isoformat() if self.planning_date else None,
            "depot_id": self.depot_id,
            "depot": self.depot.to_dict() if self.depot else None,
            "priority_mode": self.priority_mode,
            "routing_source": self.routing_source,
            "routing_warning": self.routing_warning,
            "assumptions": self.get_assumptions(),
            "explanation": self.get_explanation(),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "results": results_map,
        }
        if include_routes:
            data["routes"] = {
                "baseline": [vr.to_dict(include_stops=True) for vr in self.vehicle_routes if vr.plan_type == "baseline"],
                "optimized": [vr.to_dict(include_stops=True) for vr in self.vehicle_routes if vr.plan_type == "optimized"],
            }
        return data


class OptimizationResult(db.Model):
    __tablename__ = "optimization_results"

    id = db.Column(db.Integer, primary_key=True)
    route_plan_id = db.Column(db.Integer, db.ForeignKey("route_plans.id"), nullable=False)
    plan_type = db.Column(db.String(20), nullable=False)  # 'baseline' or 'optimized'
    feasible = db.Column(db.Boolean, default=True, nullable=False)
    status_message = db.Column(db.Text, nullable=True)
    total_distance_km = db.Column(db.Float, nullable=False, default=0.0)
    total_travel_time_min = db.Column(db.Float, nullable=False, default=0.0)
    total_service_time_min = db.Column(db.Float, nullable=False, default=0.0)
    total_duration_min = db.Column(db.Float, nullable=False, default=0.0)
    total_waste_kg = db.Column(db.Float, nullable=False, default=0.0)
    fuel_breakdown_json = db.Column(db.Text, nullable=False, default="{}")
    total_fuel_cost = db.Column(db.Float, nullable=False, default=0.0)
    total_operating_cost = db.Column(db.Float, nullable=False, default=0.0)
    total_emissions_kg = db.Column(db.Float, nullable=False, default=0.0)
    tailpipe_emissions_kg = db.Column(db.Float, nullable=False, default=0.0)
    electricity_emissions_kg = db.Column(db.Float, nullable=False, default=0.0)
    assigned_points_count = db.Column(db.Integer, nullable=False, default=0)
    unassigned_points_json = db.Column(db.Text, nullable=False, default="[]")
    vehicles_used_count = db.Column(db.Integer, nullable=False, default=0)

    route_plan = db.relationship("RoutePlan", back_populates="results")

    def to_dict(self):
        return {
            "id": self.id,
            "plan_type": self.plan_type,
            "feasible": self.feasible,
            "status_message": self.status_message,
            "total_distance_km": round(self.total_distance_km, 2),
            "total_travel_time_min": round(self.total_travel_time_min, 1),
            "total_service_time_min": round(self.total_service_time_min, 1),
            "total_duration_min": round(self.total_duration_min, 1),
            "total_waste_kg": round(self.total_waste_kg, 1),
            "fuel_breakdown": json.loads(self.fuel_breakdown_json or "{}"),
            "total_fuel_cost": round(self.total_fuel_cost, 2),
            "total_operating_cost": round(self.total_operating_cost, 2),
            "total_emissions_kg": round(self.total_emissions_kg, 2),
            "tailpipe_emissions_kg": round(self.tailpipe_emissions_kg, 2),
            "electricity_emissions_kg": round(self.electricity_emissions_kg, 2),
            "assigned_points_count": self.assigned_points_count,
            "unassigned_points": json.loads(self.unassigned_points_json or "[]"),
            "vehicles_used_count": self.vehicles_used_count,
        }


class VehicleRoute(db.Model):
    __tablename__ = "vehicle_routes"

    id = db.Column(db.Integer, primary_key=True)
    route_plan_id = db.Column(db.Integer, db.ForeignKey("route_plans.id"), nullable=False)
    plan_type = db.Column(db.String(20), nullable=False)  # 'baseline' or 'optimized'
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id"), nullable=False)
    vehicle_name_snapshot = db.Column(db.String(120), nullable=False)
    vehicle_reg_snapshot = db.Column(db.String(40), nullable=False)
    fuel_type_snapshot = db.Column(db.String(32), nullable=False)
    capacity_kg_snapshot = db.Column(db.Float, nullable=False)
    route_color = db.Column(db.String(16), nullable=False, default="#10b981")

    total_distance_km = db.Column(db.Float, nullable=False, default=0.0)
    travel_time_min = db.Column(db.Float, nullable=False, default=0.0)
    service_time_min = db.Column(db.Float, nullable=False, default=0.0)
    total_duration_min = db.Column(db.Float, nullable=False, default=0.0)
    total_waste_kg = db.Column(db.Float, nullable=False, default=0.0)
    utilization_pct = db.Column(db.Float, nullable=False, default=0.0)

    fuel_consumed = db.Column(db.Float, nullable=False, default=0.0)
    fuel_unit = db.Column(db.String(16), nullable=False, default="L")
    fuel_cost = db.Column(db.Float, nullable=False, default=0.0)
    operating_cost = db.Column(db.Float, nullable=False, default=0.0)
    emissions_kg = db.Column(db.Float, nullable=False, default=0.0)
    is_electricity_emission = db.Column(db.Boolean, default=False, nullable=False)

    geometry_json = db.Column(db.Text, nullable=False, default="[]")
    geometry_is_fallback = db.Column(db.Boolean, default=False, nullable=False)
    segment_details_json = db.Column(db.Text, nullable=False, default="[]")

    route_plan = db.relationship("RoutePlan", back_populates="vehicle_routes")
    vehicle = db.relationship("Vehicle")
    stops = db.relationship(
        "RouteStop",
        back_populates="vehicle_route",
        cascade="all, delete-orphan",
        order_by="RouteStop.stop_sequence",
    )

    def to_dict(self, include_stops=False):
        data = {
            "id": self.id,
            "plan_type": self.plan_type,
            "vehicle_id": self.vehicle_id,
            "vehicle_name": self.vehicle_name_snapshot,
            "registration_number": self.vehicle_reg_snapshot,
            "fuel_type": self.fuel_type_snapshot,
            "capacity_kg": self.capacity_kg_snapshot,
            "route_color": self.route_color,
            "total_distance_km": round(self.total_distance_km, 2),
            "travel_time_min": round(self.travel_time_min, 1),
            "service_time_min": round(self.service_time_min, 1),
            "total_duration_min": round(self.total_duration_min, 1),
            "total_waste_kg": round(self.total_waste_kg, 1),
            "utilization_pct": round(self.utilization_pct, 1),
            "fuel_consumed": round(self.fuel_consumed, 2),
            "fuel_unit": self.fuel_unit,
            "fuel_cost": round(self.fuel_cost, 2),
            "operating_cost": round(self.operating_cost, 2),
            "emissions_kg": round(self.emissions_kg, 2),
            "is_electricity_emission": self.is_electricity_emission,
            "geometry": json.loads(self.geometry_json or "[]"),
            "geometry_is_fallback": self.geometry_is_fallback,
            "segments": json.loads(self.segment_details_json or "[]"),
        }
        if include_stops:
            data["stops"] = [s.to_dict() for s in self.stops]
        return data


class RouteStop(db.Model):
    __tablename__ = "route_stops"

    id = db.Column(db.Integer, primary_key=True)
    vehicle_route_id = db.Column(db.Integer, db.ForeignKey("vehicle_routes.id"), nullable=False)
    stop_sequence = db.Column(db.Integer, nullable=False)
    stop_type = db.Column(db.String(20), nullable=False)  # depot_start, collection, depot_end
    collection_point_id = db.Column(db.Integer, db.ForeignKey("collection_points.id"), nullable=True)
    location_name = db.Column(db.String(140), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    arrival_min = db.Column(db.Float, nullable=False, default=0.0)
    departure_min = db.Column(db.Float, nullable=False, default=0.0)
    waste_collected_kg = db.Column(db.Float, nullable=False, default=0.0)
    cumulative_load_kg = db.Column(db.Float, nullable=False, default=0.0)
    distance_from_prev_km = db.Column(db.Float, nullable=False, default=0.0)
    duration_from_prev_min = db.Column(db.Float, nullable=False, default=0.0)

    vehicle_route = db.relationship("VehicleRoute", back_populates="stops")
    collection_point = db.relationship("CollectionPoint")

    def to_dict(self):
        return {
            "id": self.id,
            "stop_sequence": self.stop_sequence,
            "stop_type": self.stop_type,
            "collection_point_id": self.collection_point_id,
            "location_name": self.location_name,
            "latitude": round(self.latitude, 6),
            "longitude": round(self.longitude, 6),
            "arrival_min": round(self.arrival_min, 1),
            "departure_min": round(self.departure_min, 1),
            "waste_collected_kg": round(self.waste_collected_kg, 1),
            "cumulative_load_kg": round(self.cumulative_load_kg, 1),
            "distance_from_prev_km": round(self.distance_from_prev_km, 2),
            "duration_from_prev_min": round(self.duration_from_prev_min, 1),
        }


class EmissionFactor(db.Model):
    __tablename__ = "emission_factors"

    id = db.Column(db.Integer, primary_key=True)
    fuel_type = db.Column(db.String(32), unique=True, nullable=False)
    unit = db.Column(db.String(16), nullable=False)
    factor_kg_co2e_per_unit = db.Column(db.Float, nullable=False)
    emission_scope = db.Column(db.String(32), nullable=False, default="tailpipe")
    source_reference = db.Column(db.String(255), nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "fuel_type": self.fuel_type,
            "unit": self.unit,
            "factor_kg_co2e_per_unit": self.factor_kg_co2e_per_unit,
            "emission_scope": self.emission_scope,
            "source_reference": self.source_reference,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class AppSetting(db.Model):
    __tablename__ = "app_settings"

    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text, nullable=False)
    value_type = db.Column(db.String(20), nullable=False, default="string")
    category = db.Column(db.String(40), nullable=False, default="general")
    label = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)

    def typed_value(self):
        if self.value_type == "float":
            return float(self.value)
        if self.value_type == "int":
            return int(float(self.value))
        if self.value_type == "bool":
            return str(self.value).lower() in ("true", "1", "yes", "on")
        if self.value_type == "json":
            return json.loads(self.value)
        return self.value

    def to_dict(self):
        return {
            "key": self.key,
            "value": self.typed_value(),
            "raw_value": self.value,
            "value_type": self.value_type,
            "category": self.category,
            "label": self.label,
            "description": self.description,
        }


class ServiceCache(db.Model):
    __tablename__ = "service_cache"

    cache_key = db.Column(db.String(64), primary_key=True)
    service_type = db.Column(db.String(32), nullable=False, index=True)
    payload_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

import json
from datetime import date
from flask import current_app
from app.extensions import db
from app.models import (
    User,
    Depot,
    Vehicle,
    CollectionPoint,
    RoutePlan,
    EmissionFactor,
    AppSetting,
)

DEFAULT_EMISSION_FACTORS = [
    {
        "fuel_type": "Diesel",
        "unit": "L",
        "factor_kg_co2e_per_unit": 2.68,
        "emission_scope": "tailpipe",
        "source_reference": "DEFRA / IPCC Standard Diesel Tailpipe Factor (approx. 2.68 kg CO2e/L)",
    },
    {
        "fuel_type": "Petrol",
        "unit": "L",
        "factor_kg_co2e_per_unit": 2.31,
        "emission_scope": "tailpipe",
        "source_reference": "DEFRA / IPCC Standard Petrol Tailpipe Factor (approx. 2.31 kg CO2e/L)",
    },
    {
        "fuel_type": "CNG",
        "unit": "kg",
        "factor_kg_co2e_per_unit": 2.54,
        "emission_scope": "tailpipe",
        "source_reference": "IPCC / Gaseous Fuel Compressed Natural Gas Factor (approx. 2.54 kg CO2e/kg)",
    },
    {
        "fuel_type": "Electric",
        "unit": "kWh",
        "factor_kg_co2e_per_unit": 0.72,
        "emission_scope": "electricity_indirect",
        "source_reference": "CEA India Grid Weighted Average Indirect Factor (approx. 0.72 kg CO2e/kWh; 0 tailpipe)",
    },
]

DEFAULT_SETTINGS = [
    ("currency_symbol", "₹", "string", "pricing", "Currency Symbol", "Symbol displayed for operating and fuel cost estimates."),
    ("diesel_price", "90.0", "float", "pricing", "Default Diesel Price (per L)", "Default fuel price for new Diesel vehicles."),
    ("petrol_price", "102.0", "float", "pricing", "Default Petrol Price (per L)", "Default fuel price for new Petrol vehicles."),
    ("cng_price", "82.0", "float", "pricing", "Default CNG Price (per kg)", "Default fuel price for new CNG vehicles."),
    ("electricity_price", "8.5", "float", "pricing", "Default Electricity Price (per kWh)", "Default electricity tariff for new Electric vehicles."),
    ("driver_hourly_cost", "180.0", "float", "pricing", "Crew & Overhead Cost (per hour)", "Estimated hourly crew/maintenance operating cost added to fuel cost."),
    ("load_sensitivity_alpha", "0.25", "float", "fuel", "Load Sensitivity Factor (alpha)", "Extra fuel/energy multiplier at 100% load: Factor = 1 + alpha * load_ratio."),
    ("default_avg_speed_kmh", "24.0", "float", "fuel", "Fallback Average Urban Speed (km/h)", "Used only when OSRM is unavailable and straight-line fallback runs."),
    ("fallback_circuity_factor", "1.30", "float", "fuel", "Fallback Road Circuity Multiplier", "Applied to straight-line distances only in fallback mode to approximate urban roads."),
    ("default_priority_mode", "balanced", "string", "optimization", "Default Optimization Priority", "Default objective focus in Route Planner."),
    ("solver_time_limit_sec", "8", "int", "optimization", "OR-Tools Time Limit (seconds)", "Maximum solver runtime per optimization run."),
    ("osrm_base_url", "https://router.project-osrm.org", "string", "services", "OSRM Routing Server URL", "Base URL for OpenStreetMap OSRM Table and Route APIs."),
    ("nominatim_base_url", "https://nominatim.openstreetmap.org", "string", "services", "Nominatim Geocoding URL", "Base URL for Nominatim address search and reverse geocoding."),
    ("map_center_lat", "12.9716", "float", "map", "Default Map Center Latitude", "Bengaluru demonstration map center latitude."),
    ("map_center_lng", "77.5946", "float", "map", "Default Map Center Longitude", "Bengaluru demonstration map center longitude."),
    ("map_default_zoom", "12", "int", "map", "Default Map Zoom", "Initial zoom level for Leaflet maps."),
]


def get_setting(key: str, default=None):
    setting = db.session.get(AppSetting, key)
    if setting is not None:
        return setting.typed_value()
    return default


def get_all_settings_dict() -> dict:
    settings = AppSetting.query.all()
    return {s.key: s.typed_value() for s in settings}


def ensure_defaults():
    """Ensure admin user, emission factors, and default settings exist."""
    if not User.query.filter_by(username="admin").first():
        admin = User(
            username="admin",
            full_name="Municipal Fleet Administrator",
            role="admin",
        )
        admin.set_password("admin123")
        db.session.add(admin)

    for ef_data in DEFAULT_EMISSION_FACTORS:
        if not EmissionFactor.query.filter_by(fuel_type=ef_data["fuel_type"]).first():
            db.session.add(EmissionFactor(**ef_data))

    for key, value, vtype, cat, label, desc in DEFAULT_SETTINGS:
        if not db.session.get(AppSetting, key):
            db.session.add(
                AppSetting(
                    key=key,
                    value=value,
                    value_type=vtype,
                    category=cat,
                    label=label,
                    description=desc,
                )
            )

    db.session.commit()


def seed_demo_entities():
    """Seed synthetic Bengaluru demonstration depot, vehicles, and collection points."""
    depot = Depot(
        name="Central Municipal Transfer Depot (Demo)",
        address="Synthetic Demo Depot, Kempegowda Bus Station Area, Bengaluru 560009",
        latitude=12.9767,
        longitude=77.5713,
        shift_start_time="06:00",
        is_default=True,
        is_demo=True,
    )
    db.session.add(depot)

    vehicles = [
        Vehicle(
            vehicle_code="VEH-001",
            name="Heavy Compactor Alpha (Demo)",
            registration_number="KA-01-G-1042",
            vehicle_type="Heavy Compactor",
            fuel_type="Diesel",
            capacity_kg=4000.0,
            consumption_per_100km=28.0,
            fuel_price_per_unit=90.0,
            emission_factor_per_unit=2.68,
            max_working_hours=8.0,
            is_active=True,
            is_demo=True,
        ),
        Vehicle(
            vehicle_code="VEH-002",
            name="Medium Tipper Beta (Demo)",
            registration_number="KA-01-G-2085",
            vehicle_type="Medium Tipper",
            fuel_type="Diesel",
            capacity_kg=2500.0,
            consumption_per_100km=22.0,
            fuel_price_per_unit=90.0,
            emission_factor_per_unit=2.68,
            max_working_hours=8.0,
            is_active=True,
            is_demo=True,
        ),
        Vehicle(
            vehicle_code="VEH-003",
            name="CNG Swachh Van (Demo)",
            registration_number="KA-01-G-3118",
            vehicle_type="CNG Waste Van",
            fuel_type="CNG",
            capacity_kg=1800.0,
            consumption_per_100km=18.5,
            fuel_price_per_unit=82.0,
            emission_factor_per_unit=2.54,
            max_working_hours=8.0,
            is_active=True,
            is_demo=True,
        ),
        Vehicle(
            vehicle_code="VEH-004",
            name="EV Green Loader (Demo)",
            registration_number="KA-01-G-4009",
            vehicle_type="Electric Loader",
            fuel_type="Electric",
            capacity_kg=1500.0,
            consumption_per_100km=55.0,
            fuel_price_per_unit=8.5,
            emission_factor_per_unit=0.72,
            max_working_hours=6.5,
            is_active=True,
            is_demo=True,
        ),
        Vehicle(
            vehicle_code="VEH-005",
            name="Petrol Mini Pickup (Demo)",
            registration_number="KA-01-G-5214",
            vehicle_type="Mini Pickup",
            fuel_type="Petrol",
            capacity_kg=1000.0,
            consumption_per_100km=14.5,
            fuel_price_per_unit=102.0,
            emission_factor_per_unit=2.31,
            max_working_hours=7.0,
            is_active=True,
            is_demo=True,
        ),
    ]
    db.session.add_all(vehicles)

    # Synthetic demonstration collection points across Bengaluru neighborhoods
    points = [
        ("CP-001", "Malleswaram Zone A (Demo)", "Synthetic Point near 8th Cross, Malleswaram, Bengaluru", 13.0031, 77.5643, 720.0, 12, "High", "06:30", "10:00"),
        ("CP-002", "Rajajinagar Ward 12 (Demo)", "Synthetic Point near Dr Rajkumar Rd, Rajajinagar, Bengaluru", 12.9982, 77.5530, 640.0, 10, "Medium", "06:30", "11:30"),
        ("CP-003", "Indiranagar Hub (Demo)", "Synthetic Point near 100 Feet Rd, Indiranagar, Bengaluru", 12.9784, 77.6408, 880.0, 15, "Critical", "06:30", "10:30"),
        ("CP-004", "Ulsoor Lake Sector (Demo)", "Synthetic Point near Kensington Rd, Ulsoor, Bengaluru", 12.9817, 77.6285, 510.0, 10, "Medium", None, None),
        ("CP-005", "Koramangala Block 4 (Demo)", "Synthetic Point near 80 Feet Rd, Koramangala, Bengaluru", 12.9352, 77.6245, 920.0, 16, "High", "07:00", "11:00"),
        ("CP-006", "HSR Layout Sector 2 (Demo)", "Synthetic Point near 27th Main Rd, HSR Layout, Bengaluru", 12.9121, 77.6446, 760.0, 14, "High", None, None),
        ("CP-007", "Jayanagar Complex (Demo)", "Synthetic Point near 4th Block, Jayanagar, Bengaluru", 12.9299, 77.5838, 690.0, 12, "Medium", None, None),
        ("CP-008", "Basavanagudi Market (Demo)", "Synthetic Point near Gandhi Bazaar, Basavanagudi, Bengaluru", 12.9445, 77.5714, 580.0, 11, "High", "06:15", "09:45"),
        ("CP-009", "Banashankari Stage 2 (Demo)", "Synthetic Point near Outer Ring Rd, Banashankari, Bengaluru", 12.9255, 77.5468, 540.0, 10, "Low", None, None),
        ("CP-010", "Shivajinagar Cluster (Demo)", "Synthetic Point near Russell Market, Shivajinagar, Bengaluru", 12.9857, 77.6057, 610.0, 12, "Critical", "06:15", "09:30"),
        ("CP-011", "Hebbal Flyover Zone (Demo)", "Synthetic Point near Bellary Rd, Hebbal, Bengaluru", 13.0358, 77.5970, 480.0, 10, "Medium", None, None),
        ("CP-012", "Domlur East Zone (Demo)", "Synthetic Point near Old Airport Rd, Domlur, Bengaluru", 12.9610, 77.6387, 450.0, 9, "Low", None, None),
    ]

    for code, name, addr, lat, lng, waste, dur, prio, tw_s, tw_e in points:
        db.session.add(
            CollectionPoint(
                point_code=code,
                name=name,
                address=addr,
                latitude=lat,
                longitude=lng,
                waste_kg=waste,
                service_duration_min=dur,
                priority=prio,
                time_window_start=tw_s,
                time_window_end=tw_e,
                is_demo=True,
            )
        )

    db.session.commit()


def ensure_initialized():
    """Called at startup: create tables, defaults, and demo entities + initial sample route plan if empty."""
    db.create_all()
    ensure_defaults()
    if Depot.query.count() == 0 and Vehicle.query.count() == 0 and CollectionPoint.query.count() == 0:
        seed_demo_entities()
        # Generate an initial baseline + optimized plan using offline fallback or live OSRM?
        # Keep startup fast & deterministic: generate initial demo plan with offline fallback only if no plans exist,
        # or try OSRM with short timeout! Let's try OSRM once so dashboard opens with real live calculations!
        _create_initial_demo_plan()


def _create_initial_demo_plan():
    from app.services.planner import generate_and_save_route_plan

    if RoutePlan.query.count() > 0:
        return
    depot = Depot.query.first()
    vehicles = Vehicle.query.filter_by(is_active=True).all()
    points = CollectionPoint.query.all()
    admin = User.query.filter_by(username="admin").first()
    if not depot or not vehicles or not points:
        return

    try:
        generate_and_save_route_plan(
            name="Initial Bengaluru Demo Plan",
            planning_date=date.today(),
            depot=depot,
            vehicles=vehicles,
            collection_points=points,
            priority_mode="balanced",
            user_id=admin.id if admin else None,
        )
    except Exception as exc:
        current_app.logger.warning(f"Initial demo plan generation skipped: {exc}")


def reset_demo_data():
    """Reset depots, vehicles, collection points, and route plans back to clean synthetic demo data."""
    RoutePlan.query.delete()
    CollectionPoint.query.delete()
    Vehicle.query.delete()
    Depot.query.delete()
    db.session.commit()

    ensure_defaults()
    seed_demo_entities()
    _create_initial_demo_plan()

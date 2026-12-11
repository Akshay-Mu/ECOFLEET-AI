import io
import pytest
from app import create_app
from app.extensions import db
from app.models import Vehicle, CollectionPoint, RoutePlan


@pytest.fixture
def client(tmp_path):
    db_file = tmp_path / "test_ecofleet.db"
    app = create_app(test_config={
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}",
        "SKIP_INITIAL_SEED": True,
    })
    with app.app_context():
        from app.services.seed import ensure_defaults, seed_demo_entities
        ensure_defaults()
        seed_demo_entities()

    with app.test_client() as test_client:
        yield test_client, app, db_file


def _login(client):
    return client.post("/login", data={"username": "admin", "password": "admin123"}, follow_redirects=True)


def test_auth_and_crud_and_full_optimization_workflow(client):
    c, app, _ = client

    # 1. Protected route redirects when unauthenticated
    r = c.get("/")
    assert r.status_code == 302

    # 2. Login works
    r = _login(c)
    assert r.status_code == 200
    assert b"EcoFleet AI" in r.data

    # 3. Vehicle validation & creation
    bad_v = c.post("/api/vehicles", json={
        "name": "Invalid Truck", "registration_number": "KA-99-0001",
        "vehicle_type": "Tipper", "fuel_type": "Diesel",
        "capacity_kg": -100, "consumption_per_100km": 20,
        "fuel_price_per_unit": 90, "emission_factor_per_unit": 2.68, "max_working_hours": 8
    })
    assert bad_v.status_code == 400

    good_v = c.post("/api/vehicles", json={
        "name": "Test EV Van", "registration_number": "KA-01-TEST-99",
        "vehicle_type": "EV Van", "fuel_type": "Electric",
        "capacity_kg": 1600, "consumption_per_100km": 48,
        "fuel_price_per_unit": 8.5, "emission_factor_per_unit": 0.72, "max_working_hours": 7.5
    })
    assert good_v.status_code == 201
    veh_id = good_v.get_json()["vehicle"]["id"]

    # 4. Collection point validation & CSV import
    bad_cp = c.post("/api/collection-points", json={
        "name": "Bad Lat", "latitude": 120.0, "longitude": 77.5, "waste_kg": 400
    })
    assert bad_cp.status_code == 400

    csv_data = b"name,address,latitude,longitude,waste_kg,priority\nCSV Stop 1,Test Rd,12.965,77.601,420,High\n"
    imp = c.post("/api/collection-points/import-csv", data={"file": (io.BytesIO(csv_data), "pts.csv")}, content_type="multipart/form-data")
    assert imp.status_code == 200
    assert imp.get_json()["imported"] == 1

    # 5. Run end-to-end optimization using fallback mode (deterministic offline test)
    with app.app_context():
        v_ids = [v.id for v in Vehicle.query.filter_by(is_active=True).all()]
        p_ids = [p.id for p in CollectionPoint.query.limit(8).all()]

    opt_res = c.post("/api/optimize", json={
        "name": "Automated Acceptance Plan",
        "planning_date": "2026-12-11",
        "priority_mode": "min_emissions",
        "vehicle_ids": v_ids,
        "point_ids": p_ids,
        "force_fallback": True,
    })
    assert opt_res.status_code == 201
    plan_data = opt_res.get_json()
    plan_id = plan_data["plan"]["id"]
    assert plan_data["plan"]["routing_source"] == "fallback_haversine"
    assert plan_data["plan"]["results"]["optimized"]["assigned_points_count"] == 8

    # 6. Export CSV and PDF reports
    csv_resp = c.get(f"/api/plans/{plan_id}/export-csv")
    assert csv_resp.status_code == 200
    assert b"Automated Acceptance Plan" in csv_resp.data

    pdf_resp = c.get(f"/api/plans/{plan_id}/export-pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.data.startswith(b"%PDF")

    # 7. Verify all UI pages render cleanly
    for page in ["/", "/fleet", "/collection-points", "/depot", "/planner", "/map", "/fuel-emissions", "/comparison", "/reports", "/settings"]:
        resp = c.get(page)
        assert resp.status_code == 200

    # 8. Verify data persistence in DB
    with app.app_context():
        assert db.session.get(Vehicle, veh_id) is not None
        assert db.session.get(RoutePlan, plan_id) is not None

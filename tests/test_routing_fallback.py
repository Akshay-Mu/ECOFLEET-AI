from unittest.mock import patch
import requests
from app import create_app
from app.services.routing import get_distance_time_matrix, get_route_geometry


def test_routing_fallback_when_osrm_unavailable(tmp_path):
    app = create_app(test_config={
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test_routing.db'}",
        "SKIP_INITIAL_SEED": True,
    })
    with app.app_context():
        coords = [(12.9767, 77.5713), (12.9784, 77.6408)]
        with patch("app.services.routing.requests.get", side_effect=requests.Timeout("Timeout")):
            mat = get_distance_time_matrix(coords)
            assert mat["routing_source"] == "fallback_haversine"
            assert "NOT actual OpenStreetMap road routes" in mat["warning"]
            assert mat["distances_km"][0][1] > 5.0
            assert mat["durations_min"][0][1] > 10.0

            geom = get_route_geometry(coords)
            assert geom["is_fallback"] is True
            assert len(geom["coordinates"]) == 2

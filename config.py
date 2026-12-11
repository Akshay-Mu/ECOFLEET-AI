import os
from dotenv import load_dotenv

basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(basedir, ".env"))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "ecofleet-ai-dev-secret-change-in-production")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(basedir, 'instance', 'ecofleet.db')}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # External service defaults (overridable via Settings UI or .env)
    OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")
    NOMINATIM_BASE_URL = os.environ.get("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")
    NOMINATIM_USER_AGENT = os.environ.get("NOMINATIM_USER_AGENT", "EcoFleetAI/1.0 (municipal-demo)")
    ROUTING_TIMEOUT_SECONDS = int(os.environ.get("ROUTING_TIMEOUT_SECONDS", "12"))

    # Default Bengaluru map center for demonstration
    DEFAULT_MAP_CENTER_LAT = float(os.environ.get("DEFAULT_MAP_CENTER_LAT", "12.9716"))
    DEFAULT_MAP_CENTER_LNG = float(os.environ.get("DEFAULT_MAP_CENTER_LNG", "77.5946"))
    DEFAULT_MAP_ZOOM = int(os.environ.get("DEFAULT_MAP_ZOOM", "12"))

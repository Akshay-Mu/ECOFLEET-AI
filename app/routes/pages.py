from flask import Blueprint, render_template, request
from flask_login import login_required
from app.models import Depot, Vehicle, CollectionPoint, RoutePlan, EmissionFactor, AppSetting
from app.services.seed import get_all_settings_dict
from app.services.planner import compute_comparison_metrics

pages_bp = Blueprint("pages", __name__)


def _common_context():
    settings = get_all_settings_dict()
    return {
        "settings": settings,
        "currency_symbol": settings.get("currency_symbol", "₹"),
        "map_center_lat": settings.get("map_center_lat", 12.9716),
        "map_center_lng": settings.get("map_center_lng", 77.5946),
        "map_default_zoom": settings.get("map_default_zoom", 12),
    }


def _get_selected_plan():
    plan_id = request.args.get("plan_id", type=int)
    if plan_id:
        plan = RoutePlan.query.get(plan_id)
        if plan:
            return plan
    return RoutePlan.query.order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc()).first()


@pages_bp.route("/")
@login_required
def dashboard():
    ctx = _common_context()
    latest_plan = _get_selected_plan()
    plans = RoutePlan.query.order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc()).limit(6).all()
    vehicles = Vehicle.query.order_by(Vehicle.vehicle_code).all()
    points_count = CollectionPoint.query.count()
    comparison = compute_comparison_metrics(latest_plan) if latest_plan else {}

    ctx.update({
        "active_page": "dashboard",
        "latest_plan": latest_plan,
        "recent_plans": plans,
        "vehicles": vehicles,
        "total_vehicles": len(vehicles),
        "active_vehicles": sum(1 for v in vehicles if v.is_active),
        "total_points": points_count,
        "comparison": comparison,
    })
    return render_template("dashboard.html", **ctx)


@pages_bp.route("/fleet")
@login_required
def fleet():
    ctx = _common_context()
    vehicles = Vehicle.query.order_by(Vehicle.vehicle_code).all()
    emission_factors = {ef.fuel_type: ef.to_dict() for ef in EmissionFactor.query.all()}
    ctx.update({
        "active_page": "fleet",
        "vehicles": vehicles,
        "emission_factors": emission_factors,
    })
    return render_template("fleet.html", **ctx)


@pages_bp.route("/collection-points")
@login_required
def collection_points():
    ctx = _common_context()
    points = CollectionPoint.query.order_by(CollectionPoint.point_code).all()
    depot = Depot.query.filter_by(is_default=True).first() or Depot.query.first()
    ctx.update({
        "active_page": "collection_points",
        "points": points,
        "depot": depot,
    })
    return render_template("collection_points.html", **ctx)


@pages_bp.route("/depot")
@login_required
def depot():
    ctx = _common_context()
    depots = Depot.query.order_by(Depot.is_default.desc(), Depot.id.asc()).all()
    ctx.update({
        "active_page": "depot",
        "depots": depots,
    })
    return render_template("depot.html", **ctx)


@pages_bp.route("/planner")
@login_required
def planner():
    ctx = _common_context()
    depots = Depot.query.order_by(Depot.is_default.desc(), Depot.id.asc()).all()
    vehicles = Vehicle.query.order_by(Vehicle.is_active.desc(), Vehicle.vehicle_code).all()
    points = CollectionPoint.query.order_by(CollectionPoint.point_code).all()
    latest_plan = _get_selected_plan()
    ctx.update({
        "active_page": "planner",
        "depots": depots,
        "vehicles": vehicles,
        "points": points,
        "latest_plan": latest_plan,
    })
    return render_template("planner.html", **ctx)


@pages_bp.route("/map")
@login_required
def route_map():
    ctx = _common_context()
    plans = RoutePlan.query.order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc()).all()
    selected_plan = _get_selected_plan()
    ctx.update({
        "active_page": "map",
        "plans": plans,
        "selected_plan": selected_plan,
    })
    return render_template("map.html", **ctx)


@pages_bp.route("/fuel-emissions")
@login_required
def fuel_emissions():
    ctx = _common_context()
    plans = RoutePlan.query.order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc()).all()
    selected_plan = _get_selected_plan()
    emission_factors = EmissionFactor.query.order_by(EmissionFactor.id).all()
    comparison = compute_comparison_metrics(selected_plan) if selected_plan else {}
    ctx.update({
        "active_page": "fuel_emissions",
        "plans": plans,
        "selected_plan": selected_plan,
        "emission_factors": emission_factors,
        "comparison": comparison,
    })
    return render_template("fuel_emissions.html", **ctx)


@pages_bp.route("/comparison")
@login_required
def comparison():
    ctx = _common_context()
    plans = RoutePlan.query.order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc()).all()
    selected_plan = _get_selected_plan()
    comp = compute_comparison_metrics(selected_plan) if selected_plan else {}
    ctx.update({
        "active_page": "comparison",
        "plans": plans,
        "selected_plan": selected_plan,
        "comparison": comp,
    })
    return render_template("comparison.html", **ctx)


@pages_bp.route("/reports")
@login_required
def reports():
    ctx = _common_context()
    plans = RoutePlan.query.order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc()).all()
    selected_plan = _get_selected_plan()
    comp = compute_comparison_metrics(selected_plan) if selected_plan else {}
    ctx.update({
        "active_page": "reports",
        "plans": plans,
        "selected_plan": selected_plan,
        "comparison": comp,
    })
    return render_template("reports.html", **ctx)


@pages_bp.route("/settings")
@login_required
def settings():
    ctx = _common_context()
    all_settings = AppSetting.query.order_by(AppSetting.category, AppSetting.key).all()
    emission_factors = EmissionFactor.query.order_by(EmissionFactor.id).all()
    ctx.update({
        "active_page": "settings",
        "all_settings": all_settings,
        "emission_factors": emission_factors,
    })
    return render_template("settings.html", **ctx)

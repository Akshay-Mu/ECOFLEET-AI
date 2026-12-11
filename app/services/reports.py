import csv
import io
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from app.models import RoutePlan
from app.services.planner import compute_comparison_metrics


def generate_plan_csv(route_plan: RoutePlan) -> str:
    """Generate a comprehensive CSV report including plan metadata, comparison, routes, and assumptions."""
    output = io.StringIO()
    writer = csv.writer(output)

    assumptions = route_plan.get_assumptions()
    currency = assumptions.get("currency_symbol", "₹")
    comp = compute_comparison_metrics(route_plan)

    writer.writerow(["EcoFleet AI - Fleet Route, Fuel & Carbon Optimization Report"])
    writer.writerow(["Plan Code", route_plan.plan_code])
    writer.writerow(["Plan Name", route_plan.name])
    writer.writerow(["Planning Date", route_plan.planning_date.isoformat()])
    writer.writerow(["Depot", f"{route_plan.depot.name} ({route_plan.depot.address})"])
    writer.writerow(["Optimization Priority", route_plan.priority_mode])
    writer.writerow(["Routing Source", route_plan.routing_source])
    if route_plan.routing_warning:
        writer.writerow(["Routing Notice", route_plan.routing_warning])
    writer.writerow([])

    writer.writerow(["BASELINE VS OPTIMIZED COMPARISON"])
    writer.writerow(["Metric", "Unit", "Baseline", "Optimized", "Savings (Baseline - Optimized)", "Savings (%)"])
    for key in ["distance", "travel_time", "fuel_cost", "operating_cost", "emissions"]:
        item = comp.get(key)
        if item:
            unit = currency if item["unit"] == "currency" else item["unit"]
            writer.writerow([item["label"], unit, item["baseline"], item["optimized"], item["savings"], f"{item['savings_pct']}%"])
    writer.writerow([])

    writer.writerow(["VEHICLE ROUTE DETAILS"])
    writer.writerow([
        "Plan Type", "Vehicle", "Reg. No.", "Fuel Type", "Capacity (kg)",
        "Waste Collected (kg)", "Utilization (%)", "Distance (km)", "Travel Time (min)",
        "Total Duration (min)", "Fuel/Energy Consumed", "Unit", f"Fuel Cost ({currency})",
        f"Operating Cost ({currency})", "Est. Emissions (kg CO2e)", "Emission Scope", "Stop Sequence"
    ])

    for vr in route_plan.vehicle_routes:
        stop_seq = " -> ".join(s.location_name for s in vr.stops)
        scope = "Electricity Indirect" if vr.is_electricity_emission else "Tailpipe"
        writer.writerow([
            vr.plan_type.upper(),
            vr.vehicle_name_snapshot,
            vr.vehicle_reg_snapshot,
            vr.fuel_type_snapshot,
            vr.capacity_kg_snapshot,
            round(vr.total_waste_kg, 1),
            round(vr.utilization_pct, 1),
            round(vr.total_distance_km, 2),
            round(vr.travel_time_min, 1),
            round(vr.total_duration_min, 1),
            round(vr.fuel_consumed, 2),
            vr.fuel_unit,
            round(vr.fuel_cost, 2),
            round(vr.operating_cost, 2),
            round(vr.emissions_kg, 2),
            scope,
            stop_seq,
        ])

    writer.writerow([])
    writer.writerow(["ASSUMPTIONS & EMISSION FACTORS"])
    writer.writerow(["Load Sensitivity Alpha", assumptions.get("load_sensitivity_alpha", 0.25)])
    writer.writerow(["Crew/Overhead Hourly Rate", f"{currency}{assumptions.get('driver_hourly_cost', 180.0)}/hr"])
    writer.writerow(["Methodology", "Segment fuel = (dist/100) * rate * (1 + alpha * load_ratio); Emissions = fuel * factor"])
    for ef in assumptions.get("emission_factors", []):
        writer.writerow([
            f"EF - {ef['fuel_type']}",
            f"{ef['factor_kg_co2e_per_unit']} kg CO2e/{ef['unit']}",
            ef["emission_scope"],
            ef["source_reference"],
        ])

    return output.getvalue()


def generate_plan_pdf(route_plan: RoutePlan) -> bytes:
    """Generate a clean, printable PDF report using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "EcoTitle", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor("#0f2537"), spaceAfter=4
    )
    sub_style = ParagraphStyle(
        "EcoSub", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#1b5e3a"), spaceAfter=10
    )
    h2_style = ParagraphStyle(
        "EcoH2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#0f2537"), spaceBefore=10, spaceAfter=6
    )
    small_style = ParagraphStyle(
        "EcoSmall", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#334155"), leading=11
    )

    assumptions = route_plan.get_assumptions()
    currency = assumptions.get("currency_symbol", "₹")
    if currency == "₹":
        currency_pdf = "INR "
    else:
        currency_pdf = currency
    comp = compute_comparison_metrics(route_plan)

    story = []
    story.append(Paragraph("EcoFleet AI - Route, Fuel & Carbon Optimization Report", title_style))
    story.append(Paragraph("Smarter Routes. Less Fuel. Greener Cities.", sub_style))

    meta_rows = [
        ["Plan Code:", route_plan.plan_code, "Planning Date:", route_plan.planning_date.isoformat()],
        ["Plan Name:", route_plan.name, "Priority Mode:", route_plan.priority_mode.replace("_", " ").title()],
        ["Depot:", route_plan.depot.name, "Routing Source:", route_plan.routing_source.upper()],
    ]
    meta_table = Table(meta_rows, colWidths=[28 * mm, 64 * mm, 30 * mm, 60 * mm])
    meta_table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(meta_table)

    if route_plan.routing_warning:
        story.append(Spacer(1, 5))
        story.append(Paragraph(f"<b>Routing Notice:</b> {route_plan.routing_warning}", small_style))

    story.append(Paragraph("Baseline vs Optimized Summary", h2_style))
    comp_rows = [["Parameter", "Baseline", "Optimized", "Savings", "Savings %"]]
    for key in ["distance", "travel_time", "fuel_cost", "operating_cost", "emissions"]:
        item = comp.get(key)
        if not item:
            continue
        unit = currency_pdf if item["unit"] == "currency" else f" {item['unit']}"
        b_str = f"{currency_pdf}{item['baseline']}" if item["unit"] == "currency" else f"{item['baseline']}{unit}"
        o_str = f"{currency_pdf}{item['optimized']}" if item["unit"] == "currency" else f"{item['optimized']}{unit}"
        s_str = f"{currency_pdf}{item['savings']}" if item["unit"] == "currency" else f"{item['savings']}{unit}"
        comp_rows.append([item["label"], b_str, o_str, s_str, f"{item['savings_pct']}%"])

    comp_table = Table(comp_rows, colWidths=[52 * mm, 32 * mm, 32 * mm, 36 * mm, 30 * mm])
    comp_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f2537")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(comp_table)

    story.append(Paragraph("Optimized Vehicle Route Assignments", h2_style))
    opt_routes = [vr for vr in route_plan.vehicle_routes if vr.plan_type == "optimized"]
    route_rows = [["Vehicle", "Fuel", "Waste/Cap", "Dist (km)", "Time (m)", "Fuel Used", "Op. Cost", "CO2e (kg)"]]
    for vr in opt_routes:
        route_rows.append([
            f"{vr.vehicle_name_snapshot}\n({vr.vehicle_reg_snapshot})",
            vr.fuel_type_snapshot,
            f"{vr.total_waste_kg:.0f}/{vr.capacity_kg_snapshot:.0f} kg\n({vr.utilization_pct:.0f}%)",
            f"{vr.total_distance_km:.2f}",
            f"{vr.total_duration_min:.0f}",
            f"{vr.fuel_consumed:.2f} {vr.fuel_unit}",
            f"{currency_pdf}{vr.operating_cost:.2f}",
            f"{vr.emissions_kg:.2f}",
        ])

    route_table = Table(route_rows, colWidths=[38 * mm, 16 * mm, 26 * mm, 17 * mm, 17 * mm, 24 * mm, 24 * mm, 20 * mm])
    route_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b5e3a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(route_table)

    story.append(Paragraph("Route Sequences", h2_style))
    for vr in opt_routes:
        stops_str = " -> ".join(s.location_name for s in vr.stops)
        story.append(Paragraph(f"<b>{vr.vehicle_name_snapshot}:</b> {stops_str}", small_style))
        story.append(Spacer(1, 3))

    story.append(Paragraph("Assumptions, Calculation Method & Emission Factors", h2_style))
    alpha = assumptions.get("load_sensitivity_alpha", 0.25)
    hourly = assumptions.get("driver_hourly_cost", 180.0)
    story.append(Paragraph(
        f"• <b>Fuel/Energy Estimation:</b> Calculated segment-by-segment using "
        f"(Segment Distance / 100) × Vehicle Consumption Rate × (1 + {alpha} × Load Ratio).<br/>"
        f"• <b>Operating Cost:</b> Fuel/electricity cost plus {currency_pdf}{hourly}/hr crew & overhead.<br/>"
        f"• <b>Emissions Disclaimer:</b> All CO2e values are estimates based on configured factors; "
        f"electric vehicle emissions reflect indirect grid electricity factors (0 tailpipe).",
        small_style
    ))
    story.append(Spacer(1, 4))
    for ef in assumptions.get("emission_factors", []):
        story.append(Paragraph(
            f"• <b>{ef['fuel_type']}</b>: {ef['factor_kg_co2e_per_unit']} kg CO2e/{ef['unit']} "
            f"({ef['emission_scope']}) — {ef['source_reference']}",
            small_style
        ))

    doc.build(story)
    return buffer.getvalue()

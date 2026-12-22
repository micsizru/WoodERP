from flask import Blueprint, jsonify, render_template, request
from app.services.analytics_service import AnalyticsService
from app.utils import sanitize_excel_cell

analiz_bp = Blueprint("analiz", __name__)


@analiz_bp.route("/analiz")
def analiz():
    dimension = request.args.get("dim", "product")
    if dimension not in ("product", "cari", "fabrika"):
        dimension = "product"
    days = request.args.get("days", type=int)
    if days not in (None, 30, 90, 180, 365):
        days = None

    abc = AnalyticsService.get_abc_analysis(dimension=dimension, days=days)
    inventory_health = AnalyticsService.get_inventory_health()
    trend = AnalyticsService.get_monthly_trend(6)

    critical_count = sum(1 for i in inventory_health if i["status"] == "critical")
    warning_count = sum(1 for i in inventory_health if i["status"] == "warning")
    healthy_count = sum(1 for i in inventory_health if i["status"] == "healthy")
    idle_count = sum(1 for i in inventory_health if i["status"] == "idle")

    return render_template(
        "analiz/index.html",
        abc=abc,
        inventory_health=inventory_health,
        trend=trend,
        health_counts={
            "critical": critical_count,
            "warning": warning_count,
            "healthy": healthy_count,
            "idle": idle_count,
        },
        dimension=dimension,
        days=days,
    )


@analiz_bp.route("/api/analiz/abc")
def abc_json():
    dimension = request.args.get("dim", "product")
    days = request.args.get("days", type=int)
    abc = AnalyticsService.get_abc_analysis(dimension=dimension, days=days)
    safe_rows = [
        {
            "Sira": r["rank"],
            "Kod": sanitize_excel_cell(r["code"]),
            "Ad": sanitize_excel_cell(r["label"]),
            "Sevkiyat": r["shipments"],
            "Hacim": r["volume"],
            "Pay %": r["share_pct"],
            "Kumulatif %": r["cumulative_pct"],
            "Sinif": r["abc_class"],
        }
        for r in abc["rows"]
    ]
    return jsonify(
        {
            "filename": f"WoodERP_ABC_{dimension}.xlsx",
            "dimension": abc["dimension"],
            "total_volume": abc["total_volume"],
            "data": safe_rows,
        }
    )

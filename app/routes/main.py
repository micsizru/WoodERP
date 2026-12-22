import logging
from urllib.parse import urlparse
from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.extensions import db
from app.i18n import set_current_lang, t_domain
from app.models import Fis, Partner, Product
from app.services.analytics_service import AnalyticsService
from app.services.notification_service import NotificationService
from app.services.stok_service import StokService
from app.utils import istanbul_today

main_bp = Blueprint("main", __name__)


@main_bp.app_context_processor
def inject_bekleyen_bildirim():
    sayi = 0
    genel_okunmamis = 0
    genel_liste = []
    # JSON / API isteklerinde gereksiz senkronizasyon sorgusu calistirma (1-worker dostu).
    if request.path.startswith("/api/") or request.path.startswith("/static/"):
        return dict(
            bekleyen_bildirim_sayisi=0,
            genel_bildirim_okunmamis=0,
            genel_bildirimler=[],
        )
    try:
        sayi = StokService.pending_notifications_query(istanbul_today()).count()
        genel_okunmamis, genel_liste = NotificationService.get_header_payload(limit=8)
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Context processor veritabani hatasi (bildirimler):", exc_info=True)
    except Exception:
        db.session.rollback()
        logging.critical("Context processor beklenmeyen hata:", exc_info=True)
    return dict(
        bekleyen_bildirim_sayisi=sayi,
        genel_bildirim_okunmamis=genel_okunmamis,
        genel_bildirimler=genel_liste,
    )


def _safe_redirect_back():
    target = url_for("main.index")
    if request.referrer:
        ref_url = urlparse(request.referrer)
        host_url = urlparse(request.host_url)
        if not ref_url.netloc or ref_url.netloc == host_url.netloc:
            target = request.referrer
    return target


@main_bp.route("/bildirim/okundu/<int:notif_id>", methods=["POST"])
def bildirim_okundu(notif_id):
    notif = NotificationService.mark_read(notif_id)
    if notif and notif.link_url and notif.link_url.startswith("/"):
        return redirect(notif.link_url)
    return redirect(_safe_redirect_back())


@main_bp.route("/bildirim/tumunu_okundu", methods=["POST"])
def bildirim_tumunu_okundu():
    NotificationService.mark_all_read()
    return redirect(_safe_redirect_back())


@main_bp.route("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except SQLAlchemyError:
        logging.error("Health check DB hatasi:", exc_info=True)
        return jsonify({"status": "error", "database": "disconnected"}), 503


@main_bp.route("/set-lang/<lang>")
def set_lang(lang):
    set_current_lang(lang)
    target = url_for("main.index")
    if request.referrer:
        ref_url = urlparse(request.referrer)
        host_url = urlparse(request.host_url)
        if not ref_url.netloc or ref_url.netloc == host_url.netloc:
            target = request.referrer
    return redirect(target)


@main_bp.route("/api/quick_search")
def quick_search():
    """Global ERP hizli arama (Ctrl+K komut paleti): fis, cari/fabrika ve urun."""
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"results": []})

    like = f"%{q}%"
    results = []

    partners = (
        Partner.query.filter(
            db.or_(
                Partner.firma_kodu.ilike(like),
                Partner.firma_adi.ilike(like),
                Partner.vergi_numarasi.ilike(like),
            )
        )
        .order_by(Partner.firma_kodu.asc())
        .limit(5)
        .all()
    )
    for p in partners:
        is_fabrika = p.partner_type == "fabrika"
        results.append(
            {
                "group": "partner",
                "title": f"{p.firma_adi} ({p.firma_kodu})",
                "subtitle": "Fabrika / Sevk Yeri" if is_fabrika else "Cari / Kooperatif",
                "url": url_for("kartlar.kart_detay", firma_kodu=p.firma_kodu),
                "icon": "bi-building-fill" if is_fabrika else "bi-person-badge-fill",
                "bg": "#ede7f6" if is_fabrika else "#e3f2fd",
                "fg": "#4527a0" if is_fabrika else "#1565c0",
            }
        )

    products = (
        Product.query.filter(
            db.or_(Product.code.ilike(like), Product.name.ilike(like), Product.category.ilike(like))
        )
        .limit(4)
        .all()
    )
    for pr in products:
        results.append(
            {
                "group": "product",
                "title": f"{t_domain('wood', pr.name)} ({pr.code})",
                "subtitle": f"{pr.category} · {t_domain('unit', pr.default_unit)}",
                "url": url_for("sistem.sistem", tab="anaveri"),
                "icon": "bi-tree-fill",
                "bg": "#e8f5e9",
                "fg": "#1b5e20",
            }
        )

    fisler = (
        Fis.query.filter(
            db.or_(
                Fis.doc_no.ilike(like),
                Fis.plaka_no.ilike(like),
                Fis.sevk_yeri_fis_no.ilike(like),
                Fis.sevk_eden_cari.ilike(like),
                Fis.sevk_yeri_fabrika.ilike(like),
            )
        )
        .order_by(Fis.tarih.desc(), Fis.id.desc())
        .limit(5)
        .all()
    )
    for f in fisler:
        results.append(
            {
                "group": "fis",
                "title": f"{f.doc_no} · {f.plaka_no}",
                "subtitle": f"{f.guncel_sevk_eden_cari} → {f.guncel_sevk_yeri_fabrika} ({f.tarih.strftime('%d.%m.%Y')})",
                "url": url_for("fis.fis_detay", fis_id=f.id),
                "icon": "bi-receipt-cutoff",
                "bg": "#fff3e0",
                "fg": "#e65100",
            }
        )

    return jsonify({"results": results})


@main_bp.route("/")
def index():
    dashboard = AnalyticsService.get_dashboard_summary()
    return render_template(
        "home/index.html",
        d=dashboard,
        son_fisler=dashboard["son_fisler"],
    )

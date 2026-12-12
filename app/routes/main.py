import logging
from urllib.parse import urlparse
from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from app.extensions import db
from app.i18n import set_current_lang
from app.models import Fis
from app.services.stok_service import StokService
from app.utils import istanbul_today

main_bp = Blueprint("main", __name__)


@main_bp.app_context_processor
def inject_bekleyen_bildirim():
    try:
        sayi = StokService.pending_notifications_query(istanbul_today()).count()
    except SQLAlchemyError:
        logging.error("Context processor veritabanı hatası (StokBildirim):", exc_info=True)
        sayi = 0
    except Exception:
        logging.critical("Context processor beklenmeyen hata:", exc_info=True)
        sayi = 0
    return dict(bekleyen_bildirim_sayisi=sayi)


@main_bp.route("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except SQLAlchemyError:
        logging.error("Health check DB hatası:", exc_info=True)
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


@main_bp.route("/")
def index():
    son_fisler = (
        Fis.query.options(joinedload(Fis.cari))
        .filter(Fis.aktif_mi.is_(True))
        .order_by(Fis.tarih.desc(), Fis.id.desc())
        .limit(5)
        .all()
    )
    return render_template("home/index.html", son_fisler=son_fisler)

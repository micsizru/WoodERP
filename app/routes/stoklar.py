import logging
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Fis, GelecekStok, MevcutStok, Partner, StokBildirim
from app.services.analytics_service import AnalyticsService
from app.services.kartlar_service import KartlarService
from app.services.master_data_service import MasterDataService
from app.services.stok_service import StokService
from app.utils import istanbul_today

stoklar_bp = Blueprint("stoklar", __name__)
_VALID_TABS = ("bekleyen", "mevcut", "gelecek", "gecmis")


def _resolve_tab(tab_name: str | None, default: str = "mevcut") -> str:
    if tab_name in _VALID_TABS:
        return tab_name
    return default


def _redirect_to_stoklar(default_tab: str = "mevcut"):
    target_tab = _resolve_tab(request.form.get("tab"), default=default_tab)
    return redirect(url_for("stoklar.stoklar", tab=target_tab))


@stoklar_bp.route("/api/stok_getir/<path:cari_kodu>")
def stok_getir(cari_kodu):
    try:
        mevcut_stoklar = MevcutStok.query.filter_by(cari_kodu=cari_kodu).all()
        mevcut_liste = [
            {
                "id": s.id,
                "kalem": s.kalem,
                "miktar": float(s.miktar),
                "birim": s.birim,
            }
            for s in mevcut_stoklar
        ]

        gelecek_stoklar = GelecekStok.query.filter_by(
            cari_kodu=cari_kodu, durum="bekliyor"
        ).all()
        gelecek_liste = [
            {
                "id": s.id,
                "kalem": s.kalem,
                "miktar": float(s.miktar),
                "birim": s.birim,
                "teslim_tarihi": s.teslim_tarihi.strftime("%Y-%m-%d")
                if s.teslim_tarihi
                else None,
            }
            for s in gelecek_stoklar
        ]

        return jsonify(
            {
                "durum": "basarili",
                "cari_kodu": cari_kodu,
                "mevcut_stok": mevcut_liste,
                "gelecek_stok": gelecek_liste,
            }
        )
    except SQLAlchemyError:
        logging.error("Veritabani hatasi (stok_getir - %s):", cari_kodu, exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.stok_fetch_db_error")}), 500
    except Exception:
        logging.critical("Beklenmeyen hata (stok_getir - %s):", cari_kodu, exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.internal_error")}), 500


@stoklar_bp.route("/stoklar")
def stoklar():
    bugun = istanbul_today()
    StokService.process_future_stocks()

    q_text = (request.args.get("q") or "").strip()
    cari_filter = (request.args.get("cari") or "").strip()
    mov_type = (request.args.get("mov_type") or "").strip()
    page = request.args.get("page", 1, type=int) or 1

    bekleyenler = (
        StokService.pending_notifications_query(bugun)
        .options(joinedload(StokBildirim.cari))
        .order_by(StokBildirim.id.desc())
        .all()
    )

    mevcut_q = (
        MevcutStok.query.options(joinedload(MevcutStok.cari), joinedload(MevcutStok.product))
        .outerjoin(Partner, MevcutStok.cari_kodu == Partner.firma_kodu)
    )
    if cari_filter:
        mevcut_q = mevcut_q.filter(MevcutStok.cari_kodu == cari_filter)
    if q_text:
        like = f"%{q_text}%"
        mevcut_q = mevcut_q.filter(
            db.or_(
                MevcutStok.kalem.ilike(like),
                MevcutStok.cari_kodu.ilike(like),
                Partner.firma_adi.ilike(like),
            )
        )
    mevcut_stoklar = mevcut_q.order_by(Partner.firma_adi, MevcutStok.kalem).all()

    gelecek_q = (
        GelecekStok.query.options(joinedload(GelecekStok.cari))
        .filter(GelecekStok.durum == "bekliyor")
    )
    if cari_filter:
        gelecek_q = gelecek_q.filter(GelecekStok.cari_kodu == cari_filter)
    gelecek_stoklar = gelecek_q.order_by(GelecekStok.teslim_tarihi.asc()).all()

    cariler = KartlarService.get_active_partners("cari")
    agac_cinsleri = MasterDataService.get_active_product_names()
    birimler = MasterDataService.get_active_options("birim")
    stok_saglik_map = AnalyticsService.get_stock_status_map()

    reddedilenler = (
        StokBildirim.query.outerjoin(Fis, StokBildirim.fis_id == Fis.id)
        .filter(
            StokBildirim.durum == "reddedildi",
            StokBildirim.gelecek_stok_id.isnot(None),
            db.or_(
                StokBildirim.fis_id.is_(None),
                db.and_(Fis.aktif_mi.is_(True), Fis.tarih <= bugun),
            ),
        )
        .with_entities(StokBildirim.id, StokBildirim.gelecek_stok_id)
        .all()
    )

    bekleyen_gelecek_dict = {
        b.gelecek_stok_id: b.id for b in bekleyenler if b.gelecek_stok_id
    }
    reddedilen_gelecek_dict = {g_id: b_id for (b_id, g_id) in reddedilenler}
    active_tab = _resolve_tab(request.args.get("tab"), default="mevcut")

    ledger_page = StokService.query_ledger(
        cari_kodu=cari_filter, movement_type=mov_type, search=q_text, page=page, per_page=25
    )
    processed_notifications = StokService.query_processed_notifications(page=1, per_page=15)

    return render_template(
        "stok/index.html",
        bekleyenler=bekleyenler,
        mevcut_stoklar=mevcut_stoklar,
        gelecek_stoklar=gelecek_stoklar,
        ledger_page=ledger_page,
        processed_notifications=processed_notifications,
        stok_saglik_map=stok_saglik_map,
        cariler=cariler,
        agac_cinsleri=agac_cinsleri,
        birimler=birimler,
        bekleyen_gelecek_dict=bekleyen_gelecek_dict,
        reddedilen_gelecek_dict=reddedilen_gelecek_dict,
        bugun=bugun,
        active_tab=active_tab,
        filters={"q": q_text, "cari": cari_filter, "mov_type": mov_type},
    )


@stoklar_bp.route("/stok_onayla/<int:bildirim_id>", methods=["POST"])
def stok_onayla(bildirim_id):
    try:
        note = request.form.get("note")
        if not StokService.approve_notification(bildirim_id, note=note):
            flash(t("flash.stok_already_processed"), "warning")
        else:
            flash(t("flash.stok_approved"), "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok onaylama hatasi (%s):", bildirim_id, exc_info=True)
        flash(t("flash.stok_approve_db_error"), "danger")
    return _redirect_to_stoklar("bekleyen")


@stoklar_bp.route("/stok_reddet/<int:bildirim_id>", methods=["POST"])
def stok_reddet(bildirim_id):
    try:
        note = request.form.get("note")
        if not StokService.reject_notification(bildirim_id, note=note):
            flash(t("flash.stok_already_processed"), "warning")
        else:
            flash(t("flash.stok_rejected"), "info")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok reddetme hatasi (%s):", bildirim_id, exc_info=True)
        flash(t("flash.stok_reject_db_error"), "danger")
    return _redirect_to_stoklar("bekleyen")


@stoklar_bp.route("/stok_ekle_manuel", methods=["POST"])
def stok_ekle_manuel():
    try:
        StokService.add_manual_stock(request.form)
        flash(t("flash.stok_manual_updated"), "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Manuel stok ekleme hatasi:", exc_info=True)
        flash(t("flash.stok_add_db_error"), "danger")
    return _redirect_to_stoklar("mevcut")


@stoklar_bp.route("/gelecek_stok_ekle", methods=["POST"])
def gelecek_stok_ekle():
    try:
        StokService.add_future_stock(request.form)
        flash(t("flash.stok_future_added"), "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Gelecek stok ekleme hatasi:", exc_info=True)
        flash(t("flash.stok_future_add_db_error"), "danger")
    return _redirect_to_stoklar("gelecek")


@stoklar_bp.route("/stok_sil/<tip>/<int:id>", methods=["POST"])
def stok_sil(tip, id):
    try:
        StokService.delete_stock(tip, id)
        stock_type = t("stok.type_mevcut" if tip == "mevcut" else "stok.type_gelecek")
        flash(t("flash.stok_deleted", stock_type=stock_type), "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok silme hatasi (%s/%s):", tip, id, exc_info=True)
        flash(t("flash.stok_delete_db_error"), "danger")
    return _redirect_to_stoklar("gelecek" if tip == "gelecek" else "mevcut")


@stoklar_bp.route("/stok_duzenle/<tip>/<int:id>", methods=["POST"])
def stok_duzenle(tip, id):
    try:
        StokService.update_stock(tip, id, request.form)
        stock_type = t("stok.type_mevcut" if tip == "mevcut" else "stok.type_gelecek")
        flash(t("flash.stok_updated", stock_type=stock_type), "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok guncelleme hatasi (%s/%s):", tip, id, exc_info=True)
        flash(t("flash.stok_update_db_error"), "danger")
    return _redirect_to_stoklar("gelecek" if tip == "gelecek" else "mevcut")

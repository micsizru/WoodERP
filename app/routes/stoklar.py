import logging
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t, t_domain
from app.models import Fis, GelecekStok, MevcutStok, Partner, StockLedgerEntry, StokBildirim
from app.services.analytics_service import AnalyticsService
from app.services.kartlar_service import KartlarService
from app.services.master_data_service import MasterDataService
from app.services.stok_service import StokService
from app.utils import istanbul_today, sanitize_excel_cell

stoklar_bp = Blueprint("stoklar", __name__)
_VALID_TABS = ("bekleyen", "mevcut", "gelecek")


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
    # Eski /stoklar?tab=gecmis baglantilarini ayri Stok Hareketleri sayfasina yonlendir
    if request.args.get("tab") == "gecmis":
        return redirect(
            url_for(
                "stoklar.stok_hareketleri",
                q=request.args.get("q", ""),
                cari=request.args.get("cari", ""),
                mov_type=request.args.get("mov_type", ""),
            )
        )

    bugun = istanbul_today()
    StokService.process_future_stocks()

    q_text = (request.args.get("q") or "").strip()
    cari_filter = (request.args.get("cari") or "").strip()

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

    return render_template(
        "stok/index.html",
        bekleyenler=bekleyenler,
        mevcut_stoklar=mevcut_stoklar,
        gelecek_stoklar=gelecek_stoklar,
        stok_saglik_map=stok_saglik_map,
        cariler=cariler,
        agac_cinsleri=agac_cinsleri,
        birimler=birimler,
        bekleyen_gelecek_dict=bekleyen_gelecek_dict,
        reddedilen_gelecek_dict=reddedilen_gelecek_dict,
        bugun=bugun,
        active_tab=active_tab,
        filters={"q": q_text, "cari": cari_filter},
    )


@stoklar_bp.route("/stok_hareketleri")
def stok_hareketleri():
    q_text = (request.args.get("q") or "").strip()
    cari_filter = (request.args.get("cari") or "").strip()
    mov_type = (request.args.get("mov_type") or "").strip()
    page = request.args.get("page", 1, type=int) or 1

    cariler = KartlarService.get_active_partners("cari")
    ledger_page = StokService.query_ledger(
        cari_kodu=cari_filter, movement_type=mov_type, search=q_text, page=page, per_page=25
    )
    processed_notifications = StokService.query_processed_notifications(page=1, per_page=15)

    return render_template(
        "stok/hareketler.html",
        ledger_page=ledger_page,
        processed_notifications=processed_notifications,
        cariler=cariler,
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


@stoklar_bp.route("/stok_toplu_islem", methods=["POST"])
def stok_toplu_islem():
    action = (request.form.get("action") or "").strip()
    approve_all = action == "approve_all"
    effective_action = "approve" if approve_all else action
    ids = request.form.getlist("bildirim_ids")
    note = request.form.get("note")
    try:
        processed = StokService.bulk_process_notifications(
            ids=ids,
            action=effective_action,
            approve_all=approve_all,
            note=note,
        )
        if processed > 0:
            key = "flash.stok_bulk_approved" if effective_action == "approve" else "flash.stok_bulk_rejected"
            flash(t(key, count=processed), "success")
        else:
            flash(t("flash.no_records_changed"), "info")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Toplu stok islem hatasi:", exc_info=True)
        flash(t("flash.stok_approve_db_error"), "danger")
    return _redirect_to_stoklar("bekleyen")


@stoklar_bp.route("/api/stok_hareket_excel")
def stok_hareket_excel():
    cari_filter = (request.args.get("cari") or "").strip()
    mov_type = (request.args.get("mov_type") or "").strip()
    q_text = (request.args.get("q") or "").strip()

    q = StockLedgerEntry.query.options(joinedload(StockLedgerEntry.cari))
    if cari_filter:
        q = q.filter(StockLedgerEntry.cari_kodu == cari_filter)
    if mov_type:
        q = q.filter(StockLedgerEntry.movement_type == mov_type)
    if q_text:
        like = f"%{q_text}%"
        q = q.filter(
            db.or_(
                StockLedgerEntry.entry_no.ilike(like),
                StockLedgerEntry.kalem.ilike(like),
                StockLedgerEntry.reference_doc_no.ilike(like),
                StockLedgerEntry.note.ilike(like),
                StockLedgerEntry.cari_kodu.ilike(like),
            )
        )
    entries = q.order_by(StockLedgerEntry.entry_date.desc(), StockLedgerEntry.id.desc()).all()
    mov_labels = {
        "dispatch_out": t("stok.mov_dispatch_out"),
        "delivery_in": t("stok.mov_delivery_in"),
        "manual_in": t("stok.mov_manual_in"),
        "adjustment": t("stok.mov_adjustment"),
        "reversal_in": t("stok.mov_reversal_in"),
        "reversal_out": t("stok.mov_reversal_out"),
        "delete_out": t("stok.mov_delete_out"),
    }
    data = [
        {
            "Hareket No": sanitize_excel_cell(m.entry_no),
            "Tarih": m.entry_date.strftime("%d.%m.%Y %H:%M"),
            "İşlem": sanitize_excel_cell(mov_labels.get(m.movement_type, m.movement_type)),
            "Cari Kodu": sanitize_excel_cell(m.cari_kodu),
            "Cari": sanitize_excel_cell(m.cari.firma_adi if m.cari else m.cari_kodu),
            "Ağaç Cinsi": sanitize_excel_cell(t_domain("wood", m.kalem)),
            "Önceki": float(m.qty_before),
            "Değişim": float(m.qty_change),
            "Sonraki": float(m.qty_after),
            "Birim": sanitize_excel_cell(t_domain("unit", m.birim)),
            "Belge": sanitize_excel_cell(m.reference_doc_no or "-"),
            "Not": sanitize_excel_cell(m.note or ""),
            "İşlemi Yapan": sanitize_excel_cell(m.actor),
        }
        for m in entries
    ]
    return jsonify({"filename": "WoodERP_Stok_Hareketleri.xlsx", "data": data})


@stoklar_bp.route("/api/mevcut_stok_excel")
def mevcut_stok_excel():
    cari_filter = (request.args.get("cari") or "").strip()
    q_text = (request.args.get("q") or "").strip()
    stok_saglik_map = AnalyticsService.get_stock_status_map()

    q = (
        MevcutStok.query.options(joinedload(MevcutStok.cari), joinedload(MevcutStok.product))
        .outerjoin(Partner, MevcutStok.cari_kodu == Partner.firma_kodu)
    )
    if cari_filter:
        q = q.filter(MevcutStok.cari_kodu == cari_filter)
    if q_text:
        like = f"%{q_text}%"
        q = q.filter(
            db.or_(
                MevcutStok.kalem.ilike(like),
                MevcutStok.cari_kodu.ilike(like),
                Partner.firma_adi.ilike(like),
            )
        )
    rows = q.order_by(Partner.firma_adi, MevcutStok.kalem).all()
    status_labels = {
        "critical": t("stok.health_critical"),
        "warning": t("stok.health_warning"),
        "healthy": t("stok.health_healthy"),
        "idle": t("stok.health_idle"),
    }
    data = []
    for s in rows:
        h = stok_saglik_map.get(s.id, {})
        data.append(
            {
                "Cari Kodu": sanitize_excel_cell(s.cari_kodu),
                "Cari": sanitize_excel_cell(s.cari.firma_adi if s.cari else s.cari_kodu),
                "Ağaç Cinsi": sanitize_excel_cell(t_domain("wood", s.kalem)),
                "Mevcut Miktar": float(s.miktar),
                "Birim": sanitize_excel_cell(t_domain("unit", s.birim)),
                "Kritik Eşik": float(h.get("min_stok", 0)),
                "Durum": sanitize_excel_cell(status_labels.get(h.get("status"), "-")),
            }
        )
    return jsonify({"filename": "WoodERP_Mevcut_Stoklar.xlsx", "data": data})


@stoklar_bp.route("/api/import/stok", methods=["POST"])
def import_stok():
    try:
        body = request.get_json(silent=True) or {}
        res = StokService.bulk_import_stock(body.get("rows") or [])
        return jsonify({"durum": "basarili", **res})
    except ValidationError as e:
        db.session.rollback()
        return jsonify({"durum": "hata", "mesaj": str(e)}), 400
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Toplu stok aktarim DB hatasi:", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.db_save_error")}), 500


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

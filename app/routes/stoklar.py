import logging
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from app.constants import AGAC_CINSLERI, BIRIMLER
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.models import Cari, Fis, GelecekStok, MevcutStok, StokBildirim
from app.services.stok_service import StokService
from app.utils import istanbul_today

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
                "miktar": s.miktar,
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
                "miktar": s.miktar,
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
        logging.error("Veritabanı hatası (stok_getir - %s):", cari_kodu, exc_info=True)
        return (
            jsonify(
                {"durum": "hata", "mesaj": "Stok verileri çekilirken veritabanı hatası oluştu."}
            ),
            500,
        )
    except Exception:
        logging.critical("Beklenmeyen hata (stok_getir - %s):", cari_kodu, exc_info=True)
        return (
            jsonify({"durum": "hata", "mesaj": "Sistemde beklenmeyen bir hata oluştu."}),
            500,
        )


@stoklar_bp.route("/stoklar")
def stoklar():
    bugun = istanbul_today()
    StokService.process_future_stocks()

    bekleyenler = (
        StokService.pending_notifications_query(bugun)
        .options(joinedload(StokBildirim.cari))
        .order_by(StokBildirim.id.desc())
        .all()
    )

    mevcut_stoklar = (
        MevcutStok.query.options(joinedload(MevcutStok.cari))
        .outerjoin(Cari)
        .order_by(Cari.firma_adi, MevcutStok.kalem)
        .all()
    )
    gelecek_stoklar = (
        GelecekStok.query.options(joinedload(GelecekStok.cari))
        .filter(GelecekStok.durum == "bekliyor")
        .order_by(GelecekStok.teslim_tarihi.asc())
        .all()
    )
    cariler = Cari.query.filter_by(aktif_mi=True).order_by(Cari.firma_adi).all()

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
        cariler=cariler,
        agac_cinsleri=AGAC_CINSLERI,
        birimler=BIRIMLER,
        bekleyen_gelecek_dict=bekleyen_gelecek_dict,
        reddedilen_gelecek_dict=reddedilen_gelecek_dict,
        bugun=bugun,
        active_tab=active_tab,
    )


@stoklar_bp.route("/stok_onayla/<int:bildirim_id>", methods=["POST"])
def stok_onayla(bildirim_id):
    try:
        if not StokService.approve_notification(bildirim_id):
            flash("Bu işlem zaten gerçekleştirilmiş.", "warning")
        else:
            flash("Stok işlemi başarıyla onaylandı.", "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok onaylama hatası (%s):", bildirim_id, exc_info=True)
        flash("Stok onaylanırken veritabanı hatası oluştu.", "danger")
    return _redirect_to_stoklar("bekleyen")


@stoklar_bp.route("/stok_reddet/<int:bildirim_id>", methods=["POST"])
def stok_reddet(bildirim_id):
    try:
        if not StokService.reject_notification(bildirim_id):
            flash("Bu işlem zaten gerçekleştirilmiş.", "warning")
        else:
            flash("Stok işlemi reddedildi.", "info")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok reddetme hatası (%s):", bildirim_id, exc_info=True)
        flash("Stok reddedilirken veritabanı hatası oluştu.", "danger")
    return _redirect_to_stoklar("bekleyen")


@stoklar_bp.route("/stok_ekle_manuel", methods=["POST"])
def stok_ekle_manuel():
    try:
        StokService.add_manual_stock(request.form)
        flash("Mevcut stok manuel olarak güncellendi.", "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Manuel stok ekleme hatası:", exc_info=True)
        flash("Stok eklenirken veritabanı hatası oluştu.", "danger")
    return _redirect_to_stoklar("mevcut")


@stoklar_bp.route("/gelecek_stok_ekle", methods=["POST"])
def gelecek_stok_ekle():
    try:
        StokService.add_future_stock(request.form)
        flash("Gelecek sipariş/taahhüt başarıyla eklendi.", "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Gelecek stok ekleme hatası:", exc_info=True)
        flash("Gelecek stok eklenirken veritabanı hatası oluştu.", "danger")
    return _redirect_to_stoklar("gelecek")


@stoklar_bp.route("/stok_sil/<tip>/<int:id>", methods=["POST"])
def stok_sil(tip, id):
    try:
        StokService.delete_stock(tip, id)
        flash(f"{'Mevcut' if tip == 'mevcut' else 'Gelecek'} stok kaydı silindi.", "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok silme hatası (%s/%s):", tip, id, exc_info=True)
        flash("Stok silinirken veritabanı hatası oluştu.", "danger")
    return _redirect_to_stoklar("gelecek" if tip == "gelecek" else "mevcut")


@stoklar_bp.route("/stok_duzenle/<tip>/<int:id>", methods=["POST"])
def stok_duzenle(tip, id):
    try:
        StokService.update_stock(tip, id, request.form)
        flash(f"{'Mevcut' if tip == 'mevcut' else 'Gelecek'} stok kaydı güncellendi.", "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Stok güncelleme hatası (%s/%s):", tip, id, exc_info=True)
        flash("Stok güncellenirken veritabanı hatası oluştu.", "danger")
    return _redirect_to_stoklar("gelecek" if tip == "gelecek" else "mevcut")

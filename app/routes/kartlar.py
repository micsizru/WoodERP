import logging
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Partner
from app.services.kartlar_service import KartlarService

kartlar_bp = Blueprint("kartlar", __name__)


@kartlar_bp.route("/kartlar")
def kartlar():
    """Cari ve Fabrika kartlarini arama, aktif/arsiv filtresi ve toplu hacim sorgusuyla listeler."""
    search = (request.args.get("q") or "").strip()
    arsiv_modu = request.args.get("arsiv", "0") == "1"
    active_tab = request.args.get("tab", "cari")
    if active_tab not in ("cari", "fabrika"):
        active_tab = "cari"

    cariler = KartlarService.list_partners("cari", include_archived=arsiv_modu, search=search)
    fabrikalar = KartlarService.list_partners("fabrika", include_archived=arsiv_modu, search=search)

    cari_hacimler = KartlarService.get_all_hacimler("cari")
    fabrika_hacimler = KartlarService.get_all_hacimler("fabrika")
    arsiv_cari_sayisi = Partner.query.filter_by(partner_type="cari", aktif_mi=False).count()
    arsiv_fabrika_sayisi = Partner.query.filter_by(partner_type="fabrika", aktif_mi=False).count()

    return render_template(
        "kartlar/index.html",
        cariler=cariler,
        fabrikalar=fabrikalar,
        cari_hacimler=cari_hacimler,
        fabrika_hacimler=fabrika_hacimler,
        arsiv_modu=arsiv_modu,
        search=search,
        active_tab=active_tab,
        arsiv_sayisi=arsiv_cari_sayisi + arsiv_fabrika_sayisi,
    )


@kartlar_bp.route("/kart/<firma_kodu>")
def kart_detay(firma_kodu):
    try:
        ctx = KartlarService.get_partner_detail(firma_kodu)
        return render_template("kartlar/detail.html", **ctx)
    except EntityNotFoundError:
        return render_template("errors/404.html"), 404


@kartlar_bp.route("/kart_ekle/<tur>", methods=["POST"])
def kart_ekle(tur):
    try:
        yeni_kod = KartlarService.add_kart(tur, request.form)
        entity = t("common.cari" if tur == "cari" else "common.fabrika")
        flash(t("flash.kart_added", entity=entity, code=yeni_kod), "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Kart ekleme DB hatasi (%s):", tur, exc_info=True)
        flash(t("flash.kart_add_db_error"), "danger")
    return redirect(url_for("kartlar.kartlar", tab=tur if tur in ("cari", "fabrika") else "cari"))


@kartlar_bp.route("/kart_duzenle/<tur>/<firma_kodu>", methods=["POST"])
def kart_duzenle(tur, firma_kodu):
    try:
        KartlarService.edit_kart(tur, firma_kodu, request.form)
        entity = t("common.cari" if tur == "cari" else "common.fabrika")
        flash(t("flash.kart_updated", entity=entity), "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Kart guncelleme DB hatasi (%s/%s):", tur, firma_kodu, exc_info=True)
        flash(t("flash.kart_update_db_error"), "danger")
    return redirect(url_for("kartlar.kartlar", tab=tur if tur in ("cari", "fabrika") else "cari"))


@kartlar_bp.route("/kart_sil/<tur>/<firma_kodu>", methods=["POST"])
def kart_sil(tur, firma_kodu):
    try:
        KartlarService.delete_kart(tur, firma_kodu)
        entity = t("common.cari" if tur == "cari" else "common.fabrika")
        flash(t("flash.kart_deleted", entity=entity), "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Kart silme DB hatasi (%s/%s):", tur, firma_kodu, exc_info=True)
        flash(t("flash.kart_delete_db_error"), "danger")
    return redirect(url_for("kartlar.kartlar", tab=tur if tur in ("cari", "fabrika") else "cari"))


@kartlar_bp.route("/kart_geri_yukle/<tur>/<firma_kodu>", methods=["POST"])
def kart_geri_yukle(tur, firma_kodu):
    try:
        KartlarService.restore_kart(tur, firma_kodu)
        flash(t("flash.kart_restored", code=firma_kodu), "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Kart geri yukleme DB hatasi (%s/%s):", tur, firma_kodu, exc_info=True)
        flash(t("flash.kart_update_db_error"), "danger")
    return redirect(url_for("kartlar.kartlar", tab=tur if tur in ("cari", "fabrika") else "cari", arsiv=1))


@kartlar_bp.route("/api/import/kartlar", methods=["POST"])
def import_kartlar():
    try:
        body = request.get_json(silent=True) or {}
        tur = (body.get("tur") or "cari").strip()
        res = KartlarService.bulk_import_partners(tur, body.get("rows") or [])
        return jsonify({"durum": "basarili", **res})
    except ValidationError as e:
        db.session.rollback()
        return jsonify({"durum": "hata", "mesaj": str(e)}), 400
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Toplu kart aktarim DB hatasi:", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.db_save_error")}), 500

import logging
from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Cari, Fabrika
from app.services.kartlar_service import KartlarService

kartlar_bp = Blueprint("kartlar", __name__)


@kartlar_bp.route("/kartlar")
def kartlar():
    """Tüm aktif Cari ve Fabrika kartlarını ve toplu hesaplanan işlem hacimlerini listeler."""
    cariler = Cari.query.filter_by(aktif_mi=True).order_by(Cari.firma_kodu).all()
    fabrikalar = Fabrika.query.filter_by(aktif_mi=True).order_by(Fabrika.firma_kodu).all()

    cari_hacimler = KartlarService.get_all_hacimler("cari")
    fabrika_hacimler = KartlarService.get_all_hacimler("fabrika")

    return render_template(
        "kartlar/index.html",
        cariler=cariler,
        fabrikalar=fabrikalar,
        cari_hacimler=cari_hacimler,
        fabrika_hacimler=fabrika_hacimler,
    )


@kartlar_bp.route("/kart_ekle/<tur>", methods=["POST"])
def kart_ekle(tur):
    try:
        yeni_kod = KartlarService.add_kart(tur, request.form)
        entity = t("common.cari" if tur == "cari" else "common.fabrika")
        flash(
            t("flash.kart_added", entity=entity, code=yeni_kod),
            "success",
        )
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Kart ekleme DB hatası (%s):", tur, exc_info=True)
        flash(t("flash.kart_add_db_error"), "danger")
    return redirect(url_for("kartlar.kartlar"))


@kartlar_bp.route("/kart_duzenle/<tur>/<firma_kodu>", methods=["POST"])
def kart_duzenle(tur, firma_kodu):
    try:
        KartlarService.edit_kart(tur, firma_kodu, request.form)
        entity = t("common.cari" if tur == "cari" else "common.fabrika")
        flash(
            t("flash.kart_updated", entity=entity),
            "success",
        )
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Kart güncelleme DB hatası (%s/%s):", tur, firma_kodu, exc_info=True)
        flash(t("flash.kart_update_db_error"), "danger")
    return redirect(url_for("kartlar.kartlar"))


@kartlar_bp.route("/kart_sil/<tur>/<firma_kodu>", methods=["POST"])
def kart_sil(tur, firma_kodu):
    try:
        KartlarService.delete_kart(tur, firma_kodu)
        entity = t("common.cari" if tur == "cari" else "common.fabrika")
        flash(
            t("flash.kart_deleted", entity=entity),
            "success",
        )
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Kart silme DB hatası (%s/%s):", tur, firma_kodu, exc_info=True)
        flash(t("flash.kart_delete_db_error"), "danger")
    return redirect(url_for("kartlar.kartlar"))

import logging
from flask import Blueprint, flash, jsonify, render_template, request
from sqlalchemy.exc import SQLAlchemyError
from app.exceptions import ValidationError
from app.extensions import db
from app.i18n import get_months, t
from app.models import Fis, FisDetayi, Partner
from app.services.kartlar_service import KartlarService
from app.services.master_data_service import MasterDataService
from app.services.report_service import ReportService
from app.utils import istanbul_today

raporlar_bp = Blueprint("raporlar", __name__)


def _get_distinct_filter_values(model_col, master_values: list[str]) -> list[str]:
    """Master data degerlerini ve gecmis fislerde gecen ek degerleri tekilleştirir."""
    seen: set[str] = set()
    ordered: list[str] = []
    for val in master_values:
        if val and val not in seen:
            seen.add(val)
            ordered.append(val)
    extras = (
        db.session.query(model_col)
        .join(Fis, Fis.id == FisDetayi.fis_id)
        .filter(Fis.aktif_mi.is_(True))
        .distinct()
        .all()
    )
    for (val,) in sorted(extras, key=lambda x: x[0] or ""):
        if val and val not in seen:
            seen.add(val)
            ordered.append(val)
    return ordered


@raporlar_bp.route("/raporlar")
def raporlar():
    bugun = istanbul_today()
    en_eski = (
        db.session.query(db.func.min(Fis.tarih))
        .filter(Fis.aktif_mi.is_(True))
        .scalar()
    )
    en_eski_yil = en_eski.year if en_eski else bugun.year
    yillar = list(range(bugun.year, en_eski_yil - 1, -1))

    cariler = KartlarService.get_active_partners("cari")
    fabrikalar = KartlarService.get_active_partners("fabrika")
    all_partners = db.session.query(Partner.firma_kodu, Partner.firma_adi).all()
    partner_name_map = {code: name for code, name in all_partners}

    urunler = _get_distinct_filter_values(
        FisDetayi.agac_cinsi, MasterDataService.get_active_product_names()
    )
    caplar = _get_distinct_filter_values(
        FisDetayi.cap, MasterDataService.get_active_options("cap")
    )
    birimler = _get_distinct_filter_values(
        FisDetayi.birim, MasterDataService.get_active_options("birim")
    )

    try:
        report_view = ReportService.get_builder_context(request.args, partner_name_map=partner_name_map)
    except ValidationError as exc:
        flash(str(exc), "warning")
        report_view = ReportService.get_builder_context({}, partner_name_map=partner_name_map)

    return render_template(
        "raporlar/index.html",
        bugun=bugun.isoformat(),
        yillar=yillar,
        aylar=get_months(),
        cariler=cariler,
        fabrikalar=fabrikalar,
        urunler=urunler,
        caplar=caplar,
        birimler=birimler,
        **report_view,
    )


@raporlar_bp.route("/api/rapor_ozet")
def rapor_ozet():
    try:
        all_partners = db.session.query(Partner.firma_kodu, Partner.firma_adi).all()
        partner_name_map = {code: name for code, name in all_partners}
        payload = ReportService.get_summary_payload(request.args, partner_name_map=partner_name_map)
        return jsonify(payload)
    except ValidationError as e:
        return jsonify({"durum": "hata", "mesaj": str(e)}), 400
    except SQLAlchemyError:
        logging.error("Rapor ozet sorgu hatasi:", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.report_db_error")}), 500


@raporlar_bp.route("/rapor_indir")
def rapor_indir():
    try:
        payload = ReportService.get_excel_payload(request.args)
        return jsonify(payload)
    except ValidationError as e:
        return jsonify({"durum": "hata", "mesaj": str(e)}), 400
    except SQLAlchemyError:
        logging.error("Excel rapor sorgu hatasi:", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.report_db_error")}), 500


@raporlar_bp.route("/rapor_indir_pdf")
def rapor_indir_pdf():
    try:
        ctx = ReportService.get_pdf_context(request.args)
        return render_template("pdf/rapor_pdf.html", **ctx)
    except ValidationError as e:
        return render_template("errors/400.html", mesaj=str(e)), 400
    except SQLAlchemyError:
        logging.error("PDF rapor sorgu hatasi:", exc_info=True)
        return render_template("errors/500.html"), 500

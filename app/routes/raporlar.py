import logging
from flask import Blueprint, jsonify, render_template, request
from sqlalchemy.exc import SQLAlchemyError
from app.constants import TURKCE_AYLAR
from app.exceptions import ValidationError
from app.extensions import db
from app.models import Cari, Fabrika, Fis
from app.services.report_service import ReportService
from app.utils import istanbul_today

raporlar_bp = Blueprint("raporlar", __name__)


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

    cariler = Cari.query.filter_by(aktif_mi=True).order_by(Cari.firma_adi).all()
    fabrikalar = Fabrika.query.filter_by(aktif_mi=True).order_by(Fabrika.firma_adi).all()

    return render_template(
        "raporlar/index.html",
        bugun=bugun.isoformat(),
        yillar=yillar,
        aylar=TURKCE_AYLAR,
        cariler=cariler,
        fabrikalar=fabrikalar,
    )


@raporlar_bp.route("/rapor_indir")
def rapor_indir():
    try:
        payload = ReportService.get_excel_payload(request.args)
        return jsonify(payload)
    except ValidationError as e:
        return jsonify({"durum": "hata", "mesaj": str(e)}), 400
    except SQLAlchemyError:
        logging.error("Excel rapor sorgu hatası:", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": "Rapor hazırlanırken veritabanı hatası oluştu."}), 500


@raporlar_bp.route("/rapor_indir_pdf")
def rapor_indir_pdf():
    try:
        ctx = ReportService.get_pdf_context(request.args)
        return render_template("pdf/rapor_pdf.html", **ctx)
    except ValidationError as e:
        return render_template("errors/400.html", mesaj=str(e)), 400
    except SQLAlchemyError:
        logging.error("PDF rapor sorgu hatası:", exc_info=True)
        return render_template("errors/500.html"), 500

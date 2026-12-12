import logging
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from app.constants import AGAC_CINSLERI, BIRIMLER, CAPLER
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.models import Cari, Fabrika, Fis
from app.services.fis_service import FisService
from app.utils import get_istanbul_time, sanitize_excel_cell

fis_bp = Blueprint("fis", __name__)


@fis_bp.route("/yeni_fis", methods=["GET"])
def yeni_fis_formu():
    bugun = get_istanbul_time().strftime("%Y-%m-%d")
    cariler = Cari.query.filter_by(aktif_mi=True).order_by(Cari.firma_adi).all()
    fabrikalar = Fabrika.query.filter_by(aktif_mi=True).order_by(Fabrika.firma_adi).all()

    return render_template(
        "fis/create.html",
        bugun=bugun,
        agac_cinsleri=AGAC_CINSLERI,
        capler=CAPLER,
        birimler=BIRIMLER,
        cariler=cariler,
        fabrikalar=fabrikalar,
    )


@fis_bp.route("/yeni_fis", methods=["POST"])
def yeni_fis_kaydet():
    try:
        veri = request.get_json(silent=True)
        if veri is None:
            raise ValidationError("Geçerli bir JSON verisi gönderilmelidir.")
        fis_id = FisService.create_fis(veri)
        return jsonify({"durum": "basarili", "mesaj": "Fiş başarıyla kaydedildi.", "fis_id": fis_id})
    except ValidationError as e:
        db.session.rollback()
        logging.warning("Kullanıcı/Veri hatası (Yeni Fiş): %s", e)
        return jsonify({"durum": "hata", "mesaj": str(e)}), 400
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Veritabanı hatası (Yeni Fiş):", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": "Kayıt sırasında veritabanı hatası oluştu."}), 500
    except Exception:
        db.session.rollback()
        logging.critical("Bilinmeyen kritik hata (Yeni Fiş):", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": "Sistemde beklenmeyen bir hata oluştu."}), 500


@fis_bp.route("/fisleri_goruntule")
def fisleri_goruntule():
    arsiv_modu = request.args.get("arsiv", "0") == "1"
    fisler = (
        Fis.query.options(
            joinedload(Fis.cari),
            joinedload(Fis.fabrika),
            joinedload(Fis.detaylar),
        )
        .filter(Fis.aktif_mi.is_(not arsiv_modu))
        .order_by(Fis.tarih.desc(), Fis.id.desc())
        .all()
    )
    aktif_sayisi = Fis.query.filter(Fis.aktif_mi.is_(True)).count()
    arsiv_sayisi = Fis.query.filter(Fis.aktif_mi.is_(False)).count()
    return render_template(
        "fis/list.html",
        fisler=fisler,
        arsiv_modu=arsiv_modu,
        aktif_sayisi=aktif_sayisi,
        arsiv_sayisi=arsiv_sayisi,
    )


@fis_bp.route("/fis_detay/<int:fis_id>")
def fis_detay(fis_id):
    fis = (
        Fis.query.options(
            joinedload(Fis.cari),
            joinedload(Fis.fabrika),
            joinedload(Fis.detaylar),
        )
        .get_or_404(fis_id)
    )
    genel_toplam = sum(d.toplam_tutar for d in fis.detaylar)
    return render_template("fis/detail.html", fis=fis, genel_toplam=genel_toplam)


@fis_bp.route("/fis_arsivle/<int:fis_id>", methods=["POST"])
def fis_arsivle(fis_id):
    try:
        FisService.archive_fis(fis_id)
        flash("Fiş arşivlendi ve aktif listeden gizlendi (stok ve geçmiş korundu).", "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Fiş arşivleme hatası (%s):", fis_id, exc_info=True)
        flash("Fiş arşivlenirken veritabanı hatası oluştu.", "danger")
    return redirect(url_for("fis.fisleri_goruntule"))


@fis_bp.route("/fis_geri_yukle/<int:fis_id>", methods=["POST"])
def fis_geri_yukle(fis_id):
    try:
        FisService.restore_fis(fis_id)
        flash("Fiş tekrar aktif listeye alındı.", "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Fiş geri yükleme hatası (%s):", fis_id, exc_info=True)
        flash("Fiş geri yüklenirken veritabanı hatası oluştu.", "danger")
    return redirect(url_for("fis.fisleri_goruntule", arsiv=1))


@fis_bp.route("/fis_sil/<int:fis_id>", methods=["POST"])
def fis_sil(fis_id):
    try:
        FisService.delete_fis(fis_id)
        flash("Fiş kalıcı olarak silindi ve onaylı stok hareketleri geri alındı.", "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Fiş kalıcı silme hatası (%s):", fis_id, exc_info=True)
        flash("Fiş silinirken veritabanı hatası oluştu.", "danger")
    return redirect(url_for("fis.fisleri_goruntule"))


@fis_bp.route("/fis_duzenle/<int:fis_id>", methods=["GET", "POST"])
def fis_duzenle(fis_id):
    if request.method == "POST":
        try:
            veri = request.get_json(silent=True)
            if veri is None:
                raise ValidationError("Geçerli bir JSON verisi gönderilmelidir.")
            FisService.update_fis(fis_id, veri)
            return jsonify({"durum": "basarili", "mesaj": "Fiş başarıyla güncellendi."})
        except EntityNotFoundError as e:
            db.session.rollback()
            return jsonify({"durum": "hata", "mesaj": str(e)}), 404
        except ValidationError as e:
            db.session.rollback()
            logging.warning("Kullanıcı/Veri hatası (Fiş Düzenle %s): %s", fis_id, e)
            return jsonify({"durum": "hata", "mesaj": str(e)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            logging.error("Veritabanı hatası (Fiş Düzenle %s):", fis_id, exc_info=True)
            return jsonify({"durum": "hata", "mesaj": "Güncelleme sırasında veritabanı hatası oluştu."}), 500
        except Exception:
            db.session.rollback()
            logging.critical("Bilinmeyen kritik hata (Fiş Düzenle %s):", fis_id, exc_info=True)
            return jsonify({"durum": "hata", "mesaj": "Sistemde beklenmeyen bir hata oluştu."}), 500

    fis = (
        Fis.query.options(
            joinedload(Fis.cari),
            joinedload(Fis.fabrika),
            joinedload(Fis.detaylar),
        )
        .get_or_404(fis_id)
    )

    cariler = (
        Cari.query.filter(db.or_(Cari.aktif_mi.is_(True), Cari.firma_kodu == fis.cari_kodu))
        .order_by(Cari.firma_adi)
        .all()
    )
    fabrikalar = (
        Fabrika.query.filter(
            db.or_(Fabrika.aktif_mi.is_(True), Fabrika.firma_kodu == fis.fabrika_kodu)
        )
        .order_by(Fabrika.firma_adi)
        .all()
    )

    detaylar_list = [
        {
            "agac_cinsi": d.agac_cinsi,
            "cap": d.cap,
            "miktar": d.miktar,
            "birim": d.birim,
            "birim_fiyat": d.birim_fiyat,
            "toplam_tutar": d.toplam_tutar,
            "stok_disi": d.stok_disi,
        }
        for d in fis.detaylar
    ]

    return render_template(
        "fis/edit.html",
        fis=fis,
        detaylar_list=detaylar_list,
        agac_cinsleri=AGAC_CINSLERI,
        capler=CAPLER,
        birimler=BIRIMLER,
        cariler=cariler,
        fabrikalar=fabrikalar,
    )


@fis_bp.route("/tek_fis_excel/<int:fis_id>")
def tek_fis_excel(fis_id):
    fis = (
        Fis.query.options(
            joinedload(Fis.cari),
            joinedload(Fis.fabrika),
            joinedload(Fis.detaylar),
        )
        .get_or_404(fis_id)
    )

    veriler = [
        {
            "Fiş No": fis.id,
            "Tarih": fis.tarih.strftime("%d.%m.%Y"),
            "Sevk Eden Cari": sanitize_excel_cell(fis.guncel_sevk_eden_cari),
            "Fabrika": sanitize_excel_cell(fis.guncel_sevk_yeri_fabrika),
            "Sevkiyat Fiş No": sanitize_excel_cell(fis.sevk_yeri_fis_no),
            "Plaka No": sanitize_excel_cell(fis.plaka_no),
            "Ağaç Cinsi": sanitize_excel_cell(d.agac_cinsi),
            "Çap": sanitize_excel_cell(d.cap),
            "Miktar": d.miktar,
            "Birim": sanitize_excel_cell(d.birim),
            "Birim Fiyat": d.birim_fiyat,
            "Toplam Tutar": d.toplam_tutar,
        }
        for d in fis.detaylar
    ]

    return jsonify(
        {
            "filename": f"Fis_{fis.id}_{fis.guncel_sevk_eden_cari.replace(' ', '_')}_{fis.tarih}.xlsx",
            "data": veriler,
        }
    )


@fis_bp.route("/tek_fis_pdf/<int:fis_id>")
def tek_fis_pdf(fis_id):
    fis = (
        Fis.query.options(
            joinedload(Fis.cari),
            joinedload(Fis.fabrika),
            joinedload(Fis.detaylar),
        )
        .get_or_404(fis_id)
    )
    genel_toplam = sum(d.toplam_tutar for d in fis.detaylar)
    return render_template(
        "pdf/fis_pdf.html",
        fis=fis,
        genel_toplam=genel_toplam,
        simdi=get_istanbul_time(),
    )

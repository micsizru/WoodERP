import logging
from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from app.exceptions import DuplicateReceiptError, EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t, t_domain
from app.models import Fis, Partner
from app.services.audit_service import AuditService
from app.services.fis_service import FisService
from app.services.kartlar_service import KartlarService
from app.services.master_data_service import MasterDataService
from app.utils import get_istanbul_time, sanitize_excel_cell, sanitize_filename

fis_bp = Blueprint("fis", __name__)


@fis_bp.route("/yeni_fis", methods=["GET"])
def yeni_fis_formu():
    bugun = get_istanbul_time().strftime("%Y-%m-%d")
    cariler = KartlarService.get_active_partners("cari")
    fabrikalar = KartlarService.get_active_partners("fabrika")
    agac_cinsleri = MasterDataService.get_active_product_names()
    capler = MasterDataService.get_active_options("cap")
    birimler = MasterDataService.get_active_options("birim")
    urun_varsayilanlari = MasterDataService.get_product_defaults_map()

    kopya_id = request.args.get("kopya", type=int)
    kopya_fis = None
    kopya_detaylar = []
    if kopya_id:
        src = (
            db.session.query(Fis)
            .options(joinedload(Fis.detaylar))
            .filter(Fis.id == kopya_id)
            .first()
        )
        if src:
            kopya_fis = {
                "doc_no": src.doc_no,
                "cari_kodu": src.cari_kodu,
                "sevk_eden_cari": src.guncel_sevk_eden_cari,
                "fabrika_kodu": src.fabrika_kodu,
                "sevk_yeri_fabrika": src.guncel_sevk_yeri_fabrika,
                "plaka_no": src.plaka_no,
                "notes": src.notes or "",
            }
            kopya_detaylar = [
                {
                    "agac_cinsi": d.agac_cinsi,
                    "cap": d.cap,
                    "miktar": float(d.miktar),
                    "birim": d.birim,
                    "birim_fiyat": float(d.birim_fiyat),
                    "stok_disi": d.stok_disi,
                }
                for d in src.detaylar
            ]

    return render_template(
        "fis/create.html",
        bugun=bugun,
        agac_cinsleri=agac_cinsleri,
        capler=capler,
        birimler=birimler,
        urun_varsayilanlari=urun_varsayilanlari,
        cariler=cariler,
        fabrikalar=fabrikalar,
        kopya_fis=kopya_fis,
        kopya_detaylar=kopya_detaylar,
    )


@fis_bp.route("/yeni_fis", methods=["POST"])
def yeni_fis_kaydet():
    try:
        veri = request.get_json(silent=True)
        if veri is None:
            raise ValidationError(t("api.invalid_json"))
        fis_id = FisService.create_fis(veri)
        fis = db.session.get(Fis, fis_id)
        return jsonify(
            {
                "durum": "basarili",
                "mesaj": t("api.fis_created"),
                "fis_id": fis_id,
                "doc_no": fis.doc_no if fis else None,
            }
        )
    except DuplicateReceiptError as e:
        db.session.rollback()
        return jsonify(
            {
                "durum": "onay_gerekli",
                "duplicate_warning": True,
                "mesaj": str(e),
                "existing": e.existing,
            }
        ), 409
    except ValidationError as e:
        db.session.rollback()
        logging.warning("Kullanici/Veri hatasi (Yeni Fis): %s", e)
        return jsonify({"durum": "hata", "mesaj": str(e)}), 400
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Veritabani hatasi (Yeni Fis):", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.db_save_error")}), 500
    except Exception:
        db.session.rollback()
        logging.critical("Bilinmeyen kritik hata (Yeni Fis):", exc_info=True)
        return jsonify({"durum": "hata", "mesaj": t("api.internal_error")}), 500


@fis_bp.route("/api/fis_no_kontrol")
def fis_no_kontrol():
    """Mukerrer sevk yeri fis numarasi icin yumusak uyari kontrolu."""
    fis_no = (request.args.get("fis_no") or "").strip()
    fabrika_kodu = (request.args.get("fabrika_kodu") or "").strip() or None
    exclude_id = request.args.get("exclude_id", type=int)
    mevcut = FisService.find_duplicate_receipt_no(
        fis_no, fabrika_kodu=fabrika_kodu, exclude_fis_id=exclude_id
    )
    if mevcut:
        return jsonify(
            {
                "duplicate": True,
                "doc_no": mevcut.doc_no,
                "fis_id": mevcut.id,
                "tarih": mevcut.tarih.strftime("%d.%m.%Y"),
                "cari": mevcut.guncel_sevk_eden_cari,
            }
        )
    return jsonify({"duplicate": False})


@fis_bp.route("/fisleri_goruntule")
def fisleri_goruntule():
    arsiv_modu = request.args.get("arsiv", "0") == "1"
    search = (request.args.get("q") or "").strip()
    cari_kodu = (request.args.get("cari") or "").strip()
    fabrika_kodu = (request.args.get("fabrika") or "").strip()
    baslangic = (request.args.get("baslangic") or "").strip()
    bitis = (request.args.get("bitis") or "").strip()
    sort = (request.args.get("sort") or "tarih_desc").strip()
    page = request.args.get("page", 1, type=int) or 1
    per_page = current_app.config.get("ITEMS_PER_PAGE", 20)

    pagination = FisService.list_fis_paginated(
        arsiv_modu=arsiv_modu,
        search=search,
        cari_kodu=cari_kodu,
        fabrika_kodu=fabrika_kodu,
        baslangic=baslangic,
        bitis=bitis,
        sort=sort,
        page=page,
        per_page=per_page,
    )
    aktif_sayisi = Fis.query.filter(Fis.aktif_mi.is_(True)).count()
    arsiv_sayisi = Fis.query.filter(Fis.aktif_mi.is_(False)).count()
    cariler = KartlarService.get_active_partners("cari")
    fabrikalar = KartlarService.get_active_partners("fabrika")

    return render_template(
        "fis/list.html",
        fisler=pagination.items,
        pagination=pagination,
        arsiv_modu=arsiv_modu,
        aktif_sayisi=aktif_sayisi,
        arsiv_sayisi=arsiv_sayisi,
        cariler=cariler,
        fabrikalar=fabrikalar,
        filters={
            "q": search,
            "cari": cari_kodu,
            "fabrika": fabrika_kodu,
            "baslangic": baslangic,
            "bitis": bitis,
            "sort": sort,
        },
    )


def _get_fis_or_404(fis_id: int, include_bildirimler: bool = False) -> Fis:
    opts = [joinedload(Fis.cari), joinedload(Fis.fabrika), joinedload(Fis.detaylar)]
    if include_bildirimler:
        opts.append(joinedload(Fis.bildirimler))
    fis = db.session.query(Fis).options(*opts).filter(Fis.id == fis_id).first()
    if not fis:
        abort(404)
    return fis


@fis_bp.route("/fis_detay/<int:fis_id>")
def fis_detay(fis_id):
    fis = _get_fis_or_404(fis_id, include_bildirimler=True)
    genel_toplam = sum((float(d.toplam_tutar) for d in fis.detaylar), 0.0)
    gecmis = AuditService.recent_for_entity("Fis", fis.doc_no, limit=15)
    return render_template(
        "fis/detail.html", fis=fis, genel_toplam=genel_toplam, gecmis=gecmis
    )


@fis_bp.route("/fis_arsivle/<int:fis_id>", methods=["POST"])
def fis_arsivle(fis_id):
    try:
        FisService.archive_fis(fis_id)
        flash(t("flash.fis_archived"), "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Fis arsivleme hatasi (%s):", fis_id, exc_info=True)
        flash(t("flash.fis_archive_db_error"), "danger")
    return redirect(url_for("fis.fisleri_goruntule"))


@fis_bp.route("/fis_geri_yukle/<int:fis_id>", methods=["POST"])
def fis_geri_yukle(fis_id):
    try:
        FisService.restore_fis(fis_id)
        flash(t("flash.fis_restored"), "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Fis geri yukleme hatasi (%s):", fis_id, exc_info=True)
        flash(t("flash.fis_restore_db_error"), "danger")
    return redirect(url_for("fis.fisleri_goruntule", arsiv=1))


@fis_bp.route("/fis_sil/<int:fis_id>", methods=["POST"])
def fis_sil(fis_id):
    try:
        FisService.delete_fis(fis_id)
        flash(t("flash.fis_deleted"), "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Fis kalici silme hatasi (%s):", fis_id, exc_info=True)
        flash(t("flash.fis_delete_db_error"), "danger")
    return redirect(url_for("fis.fisleri_goruntule"))


@fis_bp.route("/fis_toplu_islem", methods=["POST"])
def fis_toplu_islem():
    action = (request.form.get("action") or "").strip()
    ids = request.form.getlist("fis_ids")
    arsiv_modu = request.form.get("arsiv", "0") == "1"
    try:
        if action not in ("archive", "restore"):
            raise ValidationError(t("validation.invalid_bulk_action"))
        count = FisService.bulk_archive_or_restore(ids, archive=(action == "archive"))
        if count > 0:
            key = "flash.fis_bulk_archived" if action == "archive" else "flash.fis_bulk_restored"
            flash(t(key, count=count), "success")
        else:
            flash(t("flash.no_records_changed"), "info")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Toplu fis islem hatasi:", exc_info=True)
        flash(t("flash.fis_archive_db_error"), "danger")
    return redirect(url_for("fis.fisleri_goruntule", arsiv=1 if arsiv_modu else 0))


@fis_bp.route("/api/fisler_secili_excel", methods=["POST"])
def fisler_secili_excel():
    body = request.get_json(silent=True) or {}
    ids = [int(i) for i in (body.get("ids") or []) if str(i).isdigit()]
    if not ids:
        return jsonify({"durum": "hata", "mesaj": t("validation.select_at_least_one")}), 400

    fisler = (
        db.session.query(Fis)
        .options(joinedload(Fis.cari), joinedload(Fis.fabrika), joinedload(Fis.detaylar))
        .filter(Fis.id.in_(ids))
        .order_by(Fis.tarih.desc(), Fis.id.desc())
        .all()
    )
    rows = []
    for fis in fisler:
        for d in fis.detaylar:
            rows.append(
                {
                    "Fiş No": sanitize_excel_cell(fis.doc_no),
                    "Tarih": fis.tarih.strftime("%d.%m.%Y"),
                    "Sevk Eden Cari": sanitize_excel_cell(fis.guncel_sevk_eden_cari),
                    "Fabrika": sanitize_excel_cell(fis.guncel_sevk_yeri_fabrika),
                    "Sevkiyat Fiş No": sanitize_excel_cell(fis.sevk_yeri_fis_no),
                    "Plaka No": sanitize_excel_cell(fis.plaka_no),
                    "Ağaç Cinsi": sanitize_excel_cell(t_domain("wood", d.agac_cinsi)),
                    "Çap": sanitize_excel_cell(t_domain("diameter", d.cap)),
                    "Miktar": float(d.miktar),
                    "Birim": sanitize_excel_cell(t_domain("unit", d.birim)),
                    "Birim Fiyat": float(d.birim_fiyat),
                    "Toplam Tutar": float(d.toplam_tutar),
                }
            )
    return jsonify(
        {
            "filename": f"WoodERP_Secili_Fisler_{len(fisler)}.xlsx",
            "data": rows,
        }
    )


@fis_bp.route("/fis_duzenle/<int:fis_id>", methods=["GET", "POST"])
def fis_duzenle(fis_id):
    if request.method == "POST":
        try:
            veri = request.get_json(silent=True)
            if veri is None:
                raise ValidationError(t("api.invalid_json"))
            FisService.update_fis(fis_id, veri)
            return jsonify({"durum": "basarili", "mesaj": t("api.fis_updated")})
        except DuplicateReceiptError as e:
            db.session.rollback()
            return jsonify(
                {
                    "durum": "onay_gerekli",
                    "duplicate_warning": True,
                    "mesaj": str(e),
                    "existing": e.existing,
                }
            ), 409
        except EntityNotFoundError as e:
            db.session.rollback()
            return jsonify({"durum": "hata", "mesaj": str(e)}), 404
        except ValidationError as e:
            db.session.rollback()
            logging.warning("Kullanici/Veri hatasi (Fis Duzenle %s): %s", fis_id, e)
            return jsonify({"durum": "hata", "mesaj": str(e)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            logging.error("Veritabani hatasi (Fis Duzenle %s):", fis_id, exc_info=True)
            return jsonify({"durum": "hata", "mesaj": t("api.db_update_error")}), 500
        except Exception:
            db.session.rollback()
            logging.critical("Bilinmeyen kritik hata (Fis Duzenle %s):", fis_id, exc_info=True)
            return jsonify({"durum": "hata", "mesaj": t("api.internal_error")}), 500

    fis = _get_fis_or_404(fis_id, include_bildirimler=True)

    cariler = (
        Partner.query.filter(
            Partner.partner_type == "cari",
            db.or_(Partner.aktif_mi.is_(True), Partner.firma_kodu == fis.cari_kodu),
        )
        .order_by(Partner.firma_adi)
        .all()
    )
    fabrikalar = (
        Partner.query.filter(
            Partner.partner_type == "fabrika",
            db.or_(Partner.aktif_mi.is_(True), Partner.firma_kodu == fis.fabrika_kodu),
        )
        .order_by(Partner.firma_adi)
        .all()
    )

    detaylar_list = [
        {
            "agac_cinsi": d.agac_cinsi,
            "cap": d.cap,
            "miktar": float(d.miktar),
            "birim": d.birim,
            "birim_fiyat": float(d.birim_fiyat),
            "toplam_tutar": float(d.toplam_tutar),
            "stok_disi": d.stok_disi,
        }
        for d in fis.detaylar
    ]

    approved_count = sum(1 for b in fis.bildirimler if b.durum == "onaylandi")
    pending_count = sum(1 for b in fis.bildirimler if b.durum == "bekliyor")
    initial_stock_summary = {
        "approvedCount": approved_count,
        "pendingCount": pending_count,
        "cariKodu": fis.cari_kodu or "",
    }

    return render_template(
        "fis/edit.html",
        fis=fis,
        detaylar_list=detaylar_list,
        initial_stock_summary=initial_stock_summary,
        agac_cinsleri=MasterDataService.get_active_product_names(),
        capler=MasterDataService.get_active_options("cap"),
        birimler=MasterDataService.get_active_options("birim"),
        urun_varsayilanlari=MasterDataService.get_product_defaults_map(),
        cariler=cariler,
        fabrikalar=fabrikalar,
    )


@fis_bp.route("/tek_fis_excel/<int:fis_id>")
def tek_fis_excel(fis_id):
    fis = _get_fis_or_404(fis_id)

    veriler = [
        {
            "Fiş No": sanitize_excel_cell(fis.doc_no),
            "Tarih": fis.tarih.strftime("%d.%m.%Y"),
            "Sevk Eden Cari": sanitize_excel_cell(fis.guncel_sevk_eden_cari),
            "Fabrika": sanitize_excel_cell(fis.guncel_sevk_yeri_fabrika),
            "Sevkiyat Fiş No": sanitize_excel_cell(fis.sevk_yeri_fis_no),
            "Plaka No": sanitize_excel_cell(fis.plaka_no),
            "Ağaç Cinsi": sanitize_excel_cell(t_domain("wood", d.agac_cinsi)),
            "Çap": sanitize_excel_cell(t_domain("diameter", d.cap)),
            "Miktar": float(d.miktar),
            "Birim": sanitize_excel_cell(t_domain("unit", d.birim)),
            "Birim Fiyat": float(d.birim_fiyat),
            "Toplam Tutar": float(d.toplam_tutar),
        }
        for d in fis.detaylar
    ]

    safe_cari = sanitize_filename(fis.guncel_sevk_eden_cari, "cari")
    safe_doc = sanitize_filename(fis.doc_no, f"Fis_{fis.id}")
    return jsonify(
        {
            "filename": f"{safe_doc}_{safe_cari}_{fis.tarih}.xlsx",
            "data": veriler,
        }
    )


@fis_bp.route("/tek_fis_pdf/<int:fis_id>")
def tek_fis_pdf(fis_id):
    fis = _get_fis_or_404(fis_id)
    genel_toplam = sum((float(d.toplam_tutar) for d in fis.detaylar), 0.0)
    return render_template(
        "pdf/fis_pdf.html",
        fis=fis,
        genel_toplam=genel_toplam,
        simdi=get_istanbul_time(),
    )

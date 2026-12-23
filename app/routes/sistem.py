import io
import json
import logging
from flask import Blueprint, Response, flash, redirect, render_template, request, send_file, url_for
from sqlalchemy.exc import SQLAlchemyError
from app.constants import URUN_KATEGORILERI
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import DimensionOption, Product
from app.services.audit_service import AuditService
from app.services.backup_service import BackupService
from app.services.master_data_service import MasterDataService
from app.services.sequence_service import SequenceService

sistem_bp = Blueprint("sistem", __name__)
_VALID_TABS = ("audit", "anaveri", "seriler", "yedek")


@sistem_bp.route("/sistem")
def sistem():
    tab = request.args.get("tab", "audit")
    if tab not in _VALID_TABS:
        tab = "audit"

    module = (request.args.get("module") or "").strip()
    action = (request.args.get("action") or "").strip()
    search = (request.args.get("q") or "").strip()
    page = request.args.get("page", 1, type=int) or 1

    audit_page = AuditService.query_logs(
        module=module, action=action, search=search, page=page, per_page=25
    )
    products = Product.query.order_by(Product.is_active.desc(), Product.category.asc(), Product.name.asc()).all()
    cap_options = DimensionOption.query.filter_by(group_type="cap").order_by(DimensionOption.sort_order.asc(), DimensionOption.id.asc()).all()
    birim_options = DimensionOption.query.filter_by(group_type="birim").order_by(DimensionOption.sort_order.asc(), DimensionOption.id.asc()).all()
    active_units = MasterDataService.get_active_options("birim")
    sequences = SequenceService.list_sequences()
    db_health = BackupService.get_database_health()

    return render_template(
        "sistem/index.html",
        active_tab=tab,
        audit_page=audit_page,
        audit_filters={"module": module, "action": action, "q": search},
        audit_modules=AuditService.get_module_choices(),
        audit_actions=AuditService.get_action_choices(),
        products=products,
        categories=URUN_KATEGORILERI,
        cap_options=cap_options,
        birim_options=birim_options,
        active_units=active_units,
        sequences=sequences,
        db_health=db_health,
    )


@sistem_bp.route("/sistem/urun_ekle", methods=["POST"])
def urun_ekle():
    try:
        prod = MasterDataService.create_product(request.form)
        flash(t("flash.product_added", code=prod.code), "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Urun ekleme hatasi:", exc_info=True)
        flash(t("api.db_save_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="anaveri"))


@sistem_bp.route("/sistem/urun_duzenle/<int:product_id>", methods=["POST"])
def urun_duzenle(product_id):
    try:
        MasterDataService.update_product(product_id, request.form)
        flash(t("flash.product_updated"), "success")
    except (ValidationError, EntityNotFoundError) as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Urun guncelleme hatasi:", exc_info=True)
        flash(t("api.db_update_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="anaveri"))


@sistem_bp.route("/sistem/urun_durum/<int:product_id>", methods=["POST"])
def urun_durum(product_id):
    try:
        prod = MasterDataService.toggle_product_status(product_id)
        flash(
            t("flash.product_activated" if prod.is_active else "flash.product_archived"),
            "success",
        )
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Urun durum hatasi:", exc_info=True)
        flash(t("api.db_update_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="anaveri"))


@sistem_bp.route("/sistem/secenek_ekle/<group_type>", methods=["POST"])
def secenek_ekle(group_type):
    try:
        MasterDataService.create_option(group_type, request.form.get("name", ""))
        flash(t("flash.option_added"), "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Secenek ekleme hatasi:", exc_info=True)
        flash(t("api.db_save_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="anaveri"))


@sistem_bp.route("/sistem/secenek_durum/<int:option_id>", methods=["POST"])
def secenek_durum(option_id):
    try:
        MasterDataService.toggle_option(option_id)
        flash(t("flash.option_updated"), "success")
    except EntityNotFoundError as e:
        flash(str(e), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logging.error("Secenek durum hatasi:", exc_info=True)
        flash(t("api.db_update_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="anaveri"))


@sistem_bp.route("/sistem/yedek/olustur", methods=["POST"])
def yedek_olustur():
    try:
        res = BackupService.save_sqlite_backup_to_disk(tag="manual")
        flash(t("flash.backup_saved_disk", name=res["filename"], size=res["size_kb"]), "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except Exception:
        db.session.rollback()
        logging.error("Sunucuya yedek alma hatasi:", exc_info=True)
        flash(t("flash.backup_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="yedek"))


@sistem_bp.route("/sistem/yedek/indir")
def yedek_indir():
    try:
        data, filename = BackupService.create_sqlite_backup_bytes()
        return send_file(
            io.BytesIO(data),
            as_attachment=True,
            download_name=filename,
            mimetype="application/x-sqlite3",
        )
    except ValidationError as e:
        flash(str(e), "danger")
        return redirect(url_for("sistem.sistem", tab="yedek"))
    except Exception:
        db.session.rollback()
        logging.error("SQLite yedek alma hatasi:", exc_info=True)
        flash(t("flash.backup_error"), "danger")
        return redirect(url_for("sistem.sistem", tab="yedek"))


@sistem_bp.route("/sistem/yedek/json")
def yedek_json():
    try:
        payload, filename = BackupService.create_json_export_payload()
        raw = json.dumps(payload, ensure_ascii=False, indent=2)
        return Response(
            raw,
            mimetype="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception:
        db.session.rollback()
        logging.error("JSON yedek alma hatasi:", exc_info=True)
        flash(t("flash.backup_error"), "danger")
        return redirect(url_for("sistem.sistem", tab="yedek"))


@sistem_bp.route("/sistem/yedek/yukle", methods=["POST"])
def yedek_yukle():
    try:
        res = BackupService.restore_any_backup(request.files.get("backup_file"))
        flash(
            t("flash.restore_success", safety=res["safety_backup"] or "-"),
            "success",
        )
    except ValidationError as e:
        flash(str(e), "danger")
    except Exception:
        db.session.rollback()
        logging.error("Yedek geri yukleme hatasi:", exc_info=True)
        flash(t("flash.restore_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="yedek"))


@sistem_bp.route("/sistem/yedek/yukle_json", methods=["POST"])
def yedek_yukle_json():
    try:
        res = BackupService.restore_json_backup(request.files.get("json_backup_file"))
        flash(
            t("flash.restore_success", safety=res["safety_backup"] or "-"),
            "success",
        )
    except ValidationError as e:
        flash(str(e), "danger")
    except Exception:
        db.session.rollback()
        logging.error("JSON yedek geri yukleme hatasi:", exc_info=True)
        flash(t("flash.restore_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="yedek"))


@sistem_bp.route("/sistem/yedek/indir_kayitli/<filename>")
def yedek_indir_kayitli(filename):
    try:
        data, safe_name = BackupService.get_saved_backup_bytes(filename)
        return send_file(
            io.BytesIO(data),
            as_attachment=True,
            download_name=safe_name,
            mimetype="application/x-sqlite3",
        )
    except ValidationError as e:
        flash(str(e), "danger")
    except Exception:
        logging.error("Kayitli yedek indirme hatasi:", exc_info=True)
        flash(t("flash.backup_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="yedek"))


@sistem_bp.route("/sistem/yedek/yukle_kayitli/<filename>", methods=["POST"])
def yedek_yukle_kayitli(filename):
    try:
        res = BackupService.restore_saved_backup(filename)
        flash(
            t("flash.restore_success", safety=res["safety_backup"] or "-"),
            "success",
        )
    except ValidationError as e:
        flash(str(e), "danger")
    except Exception:
        db.session.rollback()
        logging.error("Kayitli yedek geri yukleme hatasi:", exc_info=True)
        flash(t("flash.restore_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="yedek"))


@sistem_bp.route("/sistem/yedek/sil_kayitli/<filename>", methods=["POST"])
def yedek_sil_kayitli(filename):
    try:
        deleted = BackupService.delete_saved_backup(filename)
        flash(t("flash.saved_backup_deleted", name=deleted), "success")
    except ValidationError as e:
        flash(str(e), "danger")
    except Exception:
        db.session.rollback()
        logging.error("Kayitli yedek silme hatasi:", exc_info=True)
        flash(t("flash.backup_delete_error"), "danger")
    return redirect(url_for("sistem.sistem", tab="yedek"))

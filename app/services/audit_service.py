from datetime import date, datetime
from decimal import Decimal
import json
from flask import g, has_request_context
from app.extensions import db
from app.i18n import t
from app.models import AuditLog
from app.security_context import get_current_actor
from app.utils import get_istanbul_naive

_MODULE_LABEL_KEYS = {
    "fis": "audit.mod_fis",
    "partner": "audit.mod_partner",
    "stock": "audit.mod_stock",
    "master_data": "audit.mod_master_data",
    "system": "audit.mod_system",
}

_ACTION_LABEL_KEYS = {
    "create": "audit.act_create",
    "update": "audit.act_update",
    "archive": "audit.act_archive",
    "restore": "audit.act_restore",
    "delete": "audit.act_delete",
    "approve": "audit.act_approve",
    "reject": "audit.act_reject",
    "backup": "audit.act_backup",
    "restore_db": "audit.act_restore_db",
    "bulk_approve": "audit.act_bulk_approve",
    "bulk_reject": "audit.act_bulk_reject",
    "bulk_archive": "audit.act_bulk_archive",
    "bulk_restore": "audit.act_bulk_restore",
    "import": "audit.act_import",
}

_FIELD_LABEL_KEYS = {
    "fis_id": "audit.fld_fis_id",
    "tarih": "audit.fld_tarih",
    "cari_kodu": "audit.fld_cari_kodu",
    "fabrika_kodu": "audit.fld_fabrika_kodu",
    "plaka_no": "audit.fld_plaka_no",
    "sevk_yeri_fis_no": "audit.fld_sevk_yeri_fis_no",
    "kalem_sayisi": "audit.fld_kalem_sayisi",
    "toplam_tutar": "audit.fld_toplam_tutar",
    "stok_bildirimleri": "audit.fld_stok_bildirimleri",
    "partner_type": "audit.fld_partner_type",
    "firma_adi": "audit.fld_firma_adi",
    "vergi_dairesi": "audit.fld_vergi_dairesi",
    "vergi_numarasi": "audit.fld_vergi_numarasi",
    "firma_adres": "audit.fld_firma_adres",
    "e_posta": "audit.fld_e_posta",
    "telefon_no": "audit.fld_telefon_no",
    "notes": "audit.fld_notes",
    "note": "audit.fld_note",
    "tip": "audit.fld_tip",
    "islem_miktari": "audit.fld_islem_miktari",
    "uygulanan_miktar": "audit.fld_uygulanan_miktar",
    "reference": "audit.fld_reference",
    "before": "audit.fld_before",
    "change": "audit.fld_change",
    "after": "audit.fld_after",
    "teslim_tarihi": "audit.fld_teslim_tarihi",
    "miktar": "audit.fld_miktar",
    "birim": "audit.fld_birim",
    "min_stok": "audit.fld_min_stok",
    "min_stock_level": "audit.fld_min_stok",
    "category": "audit.fld_category",
    "default_unit": "audit.fld_default_unit",
    "default_price": "audit.fld_default_price",
    "name": "audit.fld_name",
    "kalem": "audit.fld_kalem",
    "safety_backup": "audit.fld_safety_backup",
    "row_counts": "audit.fld_row_counts",
    "sequences": "audit.fld_sequences",
    "count": "audit.fld_count",
    "skipped": "audit.fld_skipped",
    "created": "audit.fld_created",
    "updated": "audit.fld_updated",
    "pruned_count": "audit.fld_pruned_count",
    "keep_last": "audit.fld_keep_last",
}


def _humanize_value(val) -> str:
    if val is None or val == "":
        return "—"
    if isinstance(val, bool):
        return t("common.yes") if val else t("common.no")
    if isinstance(val, dict):
        return ", ".join(f"{k}: {v}" for k, v in val.items())
    if isinstance(val, list):
        return ", ".join(str(x) for x in val)
    text = str(val)
    if text == "dusum":
        return t("stok.type_out")
    if text == "ekleme":
        return t("stok.type_in")
    if text == "onceki":
        return t("audit.val_previous")
    if text == "yeniden_olusturuldu":
        return t("audit.val_resent_approval")
    if text == "cari":
        return t("common.cari")
    if text == "fabrika":
        return t("common.fabrika")
    return text


def _json_default(obj):
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return str(obj)


class AuditService:
    """Sistem genelinde islem ve degisiklik gecmisini (Audit Trail) kaydeder ve sorgular."""

    @staticmethod
    def log(
        module: str,
        action: str,
        entity_type: str,
        entity_id: str | int,
        summary: str,
        changes: dict | None = None,
        actor: str | None = None,
        created_at: datetime | None = None,
    ) -> AuditLog:
        req_id = None
        if has_request_context():
            req_id = getattr(g, "request_id", None)

        payload = None
        if changes is not None:
            payload = json.dumps(changes, ensure_ascii=False, default=_json_default)

        entry = AuditLog(
            created_at=created_at or get_istanbul_naive(),
            actor=actor or get_current_actor(),
            module=module,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            summary=(summary or "")[:255],
            changes_json=payload,
            request_id=req_id,
        )
        db.session.add(entry)
        return entry

    @staticmethod
    def query_logs(
        module: str = "",
        action: str = "",
        search: str = "",
        entity_id: str = "",
        page: int = 1,
        per_page: int = 25,
    ):
        q = AuditLog.query
        if module:
            q = q.filter(AuditLog.module == module)
        if action:
            q = q.filter(AuditLog.action == action)
        if entity_id:
            q = q.filter(AuditLog.entity_id == str(entity_id))
        if search:
            like = f"%{search.strip()}%"
            q = q.filter(
                db.or_(
                    AuditLog.summary.ilike(like),
                    AuditLog.entity_id.ilike(like),
                    AuditLog.actor.ilike(like),
                    AuditLog.changes_json.ilike(like),
                )
            )
        return q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).paginate(
            page=max(1, page), per_page=max(1, min(per_page, 100)), error_out=False
        )

    @staticmethod
    def recent_for_entity(entity_type: str, entity_id: str | int, limit: int = 15) -> list[AuditLog]:
        return (
            AuditLog.query.filter_by(entity_type=entity_type, entity_id=str(entity_id))
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .all()
        )

    @staticmethod
    def get_module_label(module: str) -> str:
        key = _MODULE_LABEL_KEYS.get(module)
        return t(key) if key else module

    @staticmethod
    def get_action_label(action: str) -> str:
        key = _ACTION_LABEL_KEYS.get(action)
        return t(key) if key else action

    @staticmethod
    def get_module_choices() -> list[tuple[str, str]]:
        return [(k, t(v)) for k, v in _MODULE_LABEL_KEYS.items()]

    @staticmethod
    def get_action_choices() -> list[tuple[str, str]]:
        return [(k, t(v)) for k, v in _ACTION_LABEL_KEYS.items()]

    @staticmethod
    def format_changes_for_humans(changes_json: str | None) -> list[dict]:
        """Ham JSON fark kaydini 55 yasindaki kullanicinin bile rahat okuyabilecegi satir listesine cevirir."""
        if not changes_json:
            return []
        try:
            data = json.loads(changes_json)
        except (TypeError, ValueError):
            return []
        if not isinstance(data, dict):
            return []

        rows: list[dict] = []
        # Eski/yeni butun nesne bicimi (orn. stok duzenleme)
        if "old" in data and "new" in data and isinstance(data["old"], dict) and isinstance(data["new"], dict):
            old_d, new_d = data["old"], data["new"]
            for key in old_d.keys() | new_d.keys():
                ov, nv = old_d.get(key), new_d.get(key)
                if ov != nv:
                    label_key = _FIELD_LABEL_KEYS.get(key)
                    rows.append(
                        {
                            "field": t(label_key) if label_key else key,
                            "old": _humanize_value(ov),
                            "new": _humanize_value(nv),
                            "is_diff": True,
                        }
                    )
            return rows

        for key, val in data.items():
            label_key = _FIELD_LABEL_KEYS.get(key)
            field_label = t(label_key) if label_key else key
            if isinstance(val, dict) and ("old" in val or "new" in val):
                rows.append(
                    {
                        "field": field_label,
                        "old": _humanize_value(val.get("old")),
                        "new": _humanize_value(val.get("new")),
                        "is_diff": True,
                    }
                )
            else:
                rows.append(
                    {
                        "field": field_label,
                        "old": None,
                        "new": _humanize_value(val),
                        "is_diff": False,
                    }
                )
        return rows

from datetime import date, datetime
from decimal import Decimal
import json
from flask import g, has_request_context
from app.extensions import db
from app.models import AuditLog
from app.security_context import get_current_actor
from app.utils import get_istanbul_naive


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

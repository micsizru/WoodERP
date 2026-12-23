import json
from app.extensions import db
from app.i18n import t
from app.models import GelecekStok, MevcutStok, Product, SystemNotification
from app.security_context import get_current_actor
from app.services.stok_service import StokService
from app.utils import istanbul_today


class NotificationService:
    """Genel ust bar bildirim merkezi (StokBildirim kuyrugundan bagimsiz).

    Her kaynak/saglayici `upsert_digest()` ile tek bir ozet bildirim yonetir;
    ornegin stoklarda 199 bekleyen onay olsa dahi zil ikonunda tek bildirim cikar.
    Ileride rol/kullanici girisi eklendiginde `recipient` alaniyla kisiye ozel
    bildirimler (orn. astlarin islem log ozetleri) dogrudan baglanabilir.
    """

    @staticmethod
    def _upsert_digest(
        key: str,
        count: int,
        category: str,
        severity: str,
        title_key: str,
        message_key: str,
        link_url: str,
        params: dict | None = None,
        recipient: str | None = None,
    ) -> bool:
        target = recipient or get_current_actor()
        row = SystemNotification.query.filter_by(key=key).first()

        if count <= 0:
            if row and row.is_active:
                row.is_active = False
                row.is_read = True
                row.fingerprint = "0"
                return True
            return False

        payload_params = params if params is not None else {"count": count}
        fp = f"{count}:{json.dumps(payload_params, sort_keys=True, ensure_ascii=False)}"
        params_json = json.dumps(payload_params, ensure_ascii=False)

        if not row:
            db.session.add(
                SystemNotification(
                    key=key,
                    category=category,
                    severity=severity,
                    title_key=title_key,
                    message_key=message_key,
                    params_json=params_json,
                    link_url=link_url,
                    recipient=target,
                    fingerprint=fp,
                    is_read=False,
                    is_active=True,
                )
            )
            return True

        changed = False
        if not row.is_active:
            row.is_active = True
            row.is_read = False
            changed = True
        if row.fingerprint != fp:
            row.fingerprint = fp
            row.params_json = params_json
            row.is_read = False
            changed = True
        if row.severity != severity:
            row.severity = severity
            changed = True
        if row.link_url != link_url:
            row.link_url = link_url
            changed = True
        return changed

    @staticmethod
    def _count_critical_stocks() -> int:
        # Tek SQL sorgusunda birim duyarli kritik stok sayisi:
        # Urun varsayilan esigi yalnizca ayni birimdeki stok satirina uygulanir (Ton vs m3 karismaz!).
        from sqlalchemy import case, func

        effective_min = case(
            (MevcutStok.min_stok.isnot(None), MevcutStok.min_stok),
            (Product.default_unit == MevcutStok.birim, func.coalesce(Product.min_stock_level, 0)),
            else_=0,
        )
        return int(
            db.session.query(func.count(MevcutStok.id))
            .outerjoin(Product, MevcutStok.product_id == Product.id)
            .filter(
                db.or_(
                    MevcutStok.miktar <= 0,
                    db.and_(effective_min > 0, MevcutStok.miktar < effective_min),
                )
            )
            .scalar()
            or 0
        )

    @staticmethod
    def sync_system_notifications() -> int:
        """Tum genel bildirim saglayicilarini esitler; her kaynak en fazla 1 kayit uretir."""
        from app.services.backup_service import BackupService

        bugun = istanbul_today()
        actor = get_current_actor()
        dirty = False

        # 1) Bekleyen stok onaylari: 1 veya 199 tane olsa da panelde sadece 1 ozet bildirim!
        pending_count = StokService.pending_notifications_query(bugun).count()
        dirty |= NotificationService._upsert_digest(
            key="pending_stock_approvals",
            count=pending_count,
            category="stock",
            severity="warning",
            title_key="notif.pending_stock_title",
            message_key="notif.pending_stock_msg",
            link_url="/stoklar?tab=bekleyen",
            params={"count": pending_count},
            recipient=actor,
        )

        # 2) Kritik seviyedeki stok kalemleri (birim duyarli SQL): tek ozet bildirim
        critical_count = NotificationService._count_critical_stocks()
        dirty |= NotificationService._upsert_digest(
            key="critical_stock_alert",
            count=critical_count,
            category="analytics",
            severity="danger",
            title_key="notif.critical_stock_title",
            message_key="notif.critical_stock_msg",
            link_url="/analiz",
            params={"count": critical_count},
            recipient=actor,
        )

        # 3) Tarihi gelmis veya gecikmis gelecek stok teslimatlari: tek ozet bildirim
        due_count = GelecekStok.query.filter(
            GelecekStok.durum == "bekliyor",
            GelecekStok.teslim_tarihi <= bugun,
        ).count()
        dirty |= NotificationService._upsert_digest(
            key="due_future_deliveries",
            count=due_count,
            category="delivery",
            severity="info",
            title_key="notif.due_delivery_title",
            message_key="notif.due_delivery_msg",
            link_url="/stoklar?tab=gelecek",
            params={"count": due_count},
            recipient=actor,
        )

        # 4) Yedek hatirlatmasi: dosya tabanli veritabaninda hic yedek yoksa veya 7+ gun eskiyse uyar
        if BackupService.get_db_path() is not None:
            binfo = BackupService.get_last_backup_info()
            if binfo["stale"]:
                msg_key = (
                    "notif.backup_stale_msg"
                    if binfo["has_backup"]
                    else "notif.backup_never_msg"
                )
                params = {"days": binfo["days_ago"]} if binfo["has_backup"] else {}
                dirty |= NotificationService._upsert_digest(
                    key="backup_reminder",
                    count=1,
                    category="system",
                    severity="warning",
                    title_key="notif.backup_reminder_title",
                    message_key=msg_key,
                    link_url="/sistem?tab=yedek",
                    params=params,
                    recipient=actor,
                )
            else:
                dirty |= NotificationService._upsert_digest(
                    key="backup_reminder",
                    count=0,
                    category="system",
                    severity="warning",
                    title_key="notif.backup_reminder_title",
                    message_key="notif.backup_never_msg",
                    link_url="/sistem?tab=yedek",
                    recipient=actor,
                )

        if dirty:
            db.session.commit()
        return pending_count

    @staticmethod
    def get_header_bundle(limit: int = 10) -> tuple[int, int, list[dict]]:
        """Tek geciste (bekleyen_stok_sayisi, okunmamis_bildirim_sayisi, liste) dondurur."""
        actor = get_current_actor()
        pending_count = NotificationService.sync_system_notifications()

        base_q = SystemNotification.query.filter(
            SystemNotification.is_active.is_(True),
            SystemNotification.recipient == actor,
        )
        unread_count = base_q.filter(SystemNotification.is_read.is_(False)).count()
        rows = (
            base_q.order_by(
                SystemNotification.is_read.asc(),
                SystemNotification.updated_at.desc(),
                SystemNotification.id.desc(),
            )
            .limit(limit)
            .all()
        )

        icon_map = {
            "stock": ("bi-box-seam-fill", "#fff3e0", "#e65100"),
            "analytics": ("bi-exclamation-triangle-fill", "#ffebee", "#c62828"),
            "delivery": ("bi-calendar-event-fill", "#e3f2fd", "#1565c0"),
            "system": ("bi-shield-exclamation", "#fff8e1", "#e65100"),
            "audit": ("bi-clock-history", "#ede7f6", "#4527a0"),
        }

        items = []
        for r in rows:
            icon, bg, fg = icon_map.get(r.category, icon_map["system"])
            items.append(
                {
                    "id": r.id,
                    "title": t(r.title_key, **r.params),
                    "message": t(r.message_key, **r.params),
                    "link_url": r.link_url or "/",
                    "is_read": r.is_read,
                    "icon": icon,
                    "bg": bg,
                    "fg": fg,
                    "updated_at": r.updated_at,
                }
            )
        return pending_count, unread_count, items

    @staticmethod
    def get_header_payload(limit: int = 10) -> tuple[int, list[dict]]:
        """Ust bar zili icin (okunmamis_sayisi, bicimlendirilmis_liste) dondurur."""
        _, unread_count, items = NotificationService.get_header_bundle(limit=limit)
        return unread_count, items

    @staticmethod
    def push(
        category: str,
        severity: str,
        title_key: str,
        message_key: str,
        link_url: str | None = None,
        params: dict | None = None,
        recipient: str | None = None,
        key: str | None = None,
    ) -> SystemNotification:
        """Gelecekteki modullerin (orn. ekip log ozeti) tek satirla bildirim olusturmasi icin."""
        notif = SystemNotification(
            key=key,
            category=category,
            severity=severity,
            title_key=title_key,
            message_key=message_key,
            params_json=json.dumps(params or {}, ensure_ascii=False),
            link_url=link_url,
            recipient=recipient or get_current_actor(),
            is_read=False,
            is_active=True,
        )
        db.session.add(notif)
        db.session.commit()
        return notif

    @staticmethod
    def mark_read(notif_id: int) -> SystemNotification | None:
        row = db.session.get(SystemNotification, notif_id)
        if not row or row.recipient != get_current_actor():
            return None
        if not row.is_read:
            row.is_read = True
            db.session.commit()
        return row

    @staticmethod
    def mark_all_read() -> int:
        actor = get_current_actor()
        updated = (
            SystemNotification.query.filter_by(recipient=actor, is_active=True, is_read=False)
            .update({"is_read": True}, synchronize_session=False)
        )
        if updated:
            db.session.commit()
        return int(updated or 0)

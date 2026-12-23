from datetime import datetime
import hashlib
import json
import os
import sqlite3
import tempfile
from flask import current_app
from app.exceptions import ValidationError
from app.extensions import db
from app.i18n import t
from app.models import AuditLog
from app.services.audit_service import AuditService
from app.services.sequence_service import SequenceService
from app.utils import get_istanbul_naive

REQUIRED_TABLES = {
    "document_sequence",
    "business_partner",
    "product",
    "dimension_option",
    "fis",
    "fis_detayi",
    "mevcut_stok",
    "gelecek_stok",
    "stok_bildirim",
    "stock_ledger",
    "audit_log",
    "system_notification",
}

# Geri yuklemede yabanci anahtar (FK) sirasina uygun ekleme sirasi
_INSERT_ORDER = [
    "document_sequence",
    "business_partner",
    "product",
    "dimension_option",
    "fis",
    "fis_detayi",
    "mevcut_stok",
    "gelecek_stok",
    "stok_bildirim",
    "stock_ledger",
    "audit_log",
    "system_notification",
]

SQLITE_MAGIC = b"SQLite format 3\x00"
STALE_BACKUP_DAYS = 7


class BackupService:
    """SQLite online backup API ve SHA-256 dogrulamali JSON yedekleme/geri yukleme servisi."""

    @staticmethod
    def get_db_path() -> str | None:
        uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
        if not uri.startswith("sqlite:///"):
            return None
        path = uri[len("sqlite:///"):]
        if path == ":memory:" or not path:
            return None
        return os.path.abspath(path)

    @staticmethod
    def _ensure_backup_dir() -> str:
        bdir = current_app.config.get("BACKUP_DIR") or os.path.join(os.getcwd(), "backups")
        os.makedirs(bdir, exist_ok=True)
        return os.path.abspath(bdir)

    @staticmethod
    def _safe_saved_backup_path(filename: str) -> str:
        """Yol gecisi (path traversal) saldirilarini engelleyerek kayitli .db dosya yolunu dondurur."""
        clean = os.path.basename((filename or "").strip())
        if not clean or clean != filename or not clean.endswith(".db"):
            raise ValidationError(t("sistem.restore_invalid_sqlite"))
        bdir = BackupService._ensure_backup_dir()
        full_path = os.path.abspath(os.path.join(bdir, clean))
        if os.path.dirname(full_path) != bdir or not os.path.isfile(full_path):
            raise ValidationError(t("sistem.saved_backup_not_found"))
        return full_path

    @staticmethod
    def _verify_sqlite_file(path: str) -> dict:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            cur = conn.cursor()
            cur.execute("PRAGMA integrity_check")
            integrity = [row[0] for row in cur.fetchall()]
            integrity_ok = integrity == ["ok"]

            cur.execute("PRAGMA foreign_key_check")
            fk_issues = cur.fetchall()

            cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = {row[0] for row in cur.fetchall()}
            missing = sorted(REQUIRED_TABLES - tables)

            cur.execute("PRAGMA journal_mode")
            journal_mode = cur.fetchone()[0]

            row_counts = {}
            for tbl in sorted(REQUIRED_TABLES & tables):
                cur.execute(f'SELECT COUNT(*) FROM "{tbl}"')
                row_counts[tbl] = cur.fetchone()[0]

            sequences = []
            if "document_sequence" in tables:
                cur.execute(
                    "SELECT series_key, prefix, last_number, padding FROM document_sequence ORDER BY series_key"
                )
                sequences = [
                    {"series_key": r[0], "prefix": r[1], "last_number": r[2], "padding": r[3]}
                    for r in cur.fetchall()
                ]

            return {
                "integrity_ok": integrity_ok,
                "integrity_messages": integrity,
                "fk_ok": len(fk_issues) == 0,
                "fk_issues": fk_issues[:10],
                "missing_tables": missing,
                "journal_mode": journal_mode,
                "row_counts": row_counts,
                "sequences": sequences,
            }
        finally:
            conn.close()

    @staticmethod
    def get_last_backup_info(stale_days: int = STALE_BACKUP_DAYS) -> dict:
        """Son alinan yedegin zamanini ve kac gun gectigini dondurur."""
        db_path = BackupService.get_db_path()
        now = get_istanbul_naive()
        latest_dt: datetime | None = None
        latest_name: str | None = None

        if db_path:
            bdir = BackupService._ensure_backup_dir()
            for fname in os.listdir(bdir):
                if not fname.endswith(".db"):
                    continue
                fpath = os.path.join(bdir, fname)
                if not os.path.isfile(fpath):
                    continue
                mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
                if latest_dt is None or mtime > latest_dt:
                    latest_dt = mtime
                    latest_name = fname

        try:
            last_audit = (
                AuditLog.query.filter_by(module="system", action="backup")
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .first()
            )
            if last_audit and last_audit.created_at:
                if latest_dt is None or last_audit.created_at > latest_dt:
                    latest_dt = last_audit.created_at
                    latest_name = last_audit.entity_id
        except Exception:
            pass

        if latest_dt is None:
            return {
                "has_backup": False,
                "last_backup_at": None,
                "last_backup_str": None,
                "last_backup_name": None,
                "days_ago": None,
                "stale": True,
            }

        delta_days = max(0, (now.date() - latest_dt.date()).days)
        return {
            "has_backup": True,
            "last_backup_at": latest_dt,
            "last_backup_str": latest_dt.strftime("%d.%m.%Y %H:%M"),
            "last_backup_name": latest_name,
            "days_ago": delta_days,
            "stale": delta_days >= stale_days,
        }

    @staticmethod
    def get_database_health() -> dict:
        db_path = BackupService.get_db_path()
        if not db_path or not os.path.exists(db_path):
            return {
                "available": False,
                "db_path": db_path,
                "size_bytes": 0,
                "integrity_ok": False,
                "fk_ok": False,
                "journal_mode": "-",
                "row_counts": {},
                "saved_backups": [],
                "last_backup": BackupService.get_last_backup_info(),
            }

        info = BackupService._verify_sqlite_file(db_path)
        size_bytes = os.path.getsize(db_path)

        bdir = BackupService._ensure_backup_dir()
        saved = []
        for fname in sorted(os.listdir(bdir), reverse=True):
            if fname.endswith(".db"):
                fpath = os.path.join(bdir, fname)
                if not os.path.isfile(fpath):
                    continue
                mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
                saved.append(
                    {
                        "filename": fname,
                        "size_kb": round(os.path.getsize(fpath) / 1024, 1),
                        "created_at_str": mtime.strftime("%d.%m.%Y %H:%M"),
                    }
                )

        info.update(
            {
                "available": True,
                "db_path": os.path.basename(db_path),
                "size_bytes": size_bytes,
                "size_kb": round(size_bytes / 1024, 1),
                "saved_backups": saved[:20],
                "last_backup": BackupService.get_last_backup_info(),
            }
        )
        return info

    @staticmethod
    def create_sqlite_backup_bytes() -> tuple[bytes, str]:
        db_path = BackupService.get_db_path()
        if not db_path or not os.path.exists(db_path):
            raise ValidationError(t("sistem.backup_sqlite_only"))

        SequenceService.ensure_core_sequences()
        stamp = get_istanbul_naive().strftime("%Y%m%d_%H%M%S")
        filename = f"wooderp_backup_{stamp}.db"

        fd, tmp_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            src = sqlite3.connect(db_path)
            dst = sqlite3.connect(tmp_path)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()

            check = BackupService._verify_sqlite_file(tmp_path)
            if not check["integrity_ok"] or not check["fk_ok"]:
                raise ValidationError(t("sistem.backup_integrity_failed"))

            with open(tmp_path, "rb") as fh:
                data = fh.read()

            AuditService.log(
                module="system",
                action="backup",
                entity_type="Database",
                entity_id=filename,
                summary=f"Tam SQLite yedeği alındı ({round(len(data)/1024, 1)} KB, tüm kod ve seriler korundu)",
                changes={"row_counts": check["row_counts"], "sequences": len(check["sequences"])},
            )
            db.session.commit()
            return data, filename
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    @staticmethod
    def save_sqlite_backup_to_disk(tag: str = "manual") -> dict:
        """Dogrulanmis SQLite yedegini dogrudan sunucudaki backups/ klasorune kaydeder."""
        db_path = BackupService.get_db_path()
        if not db_path or not os.path.exists(db_path):
            raise ValidationError(t("sistem.backup_sqlite_only"))

        SequenceService.ensure_core_sequences()
        bdir = BackupService._ensure_backup_dir()
        stamp = get_istanbul_naive().strftime("%Y%m%d_%H%M%S")
        filename = f"wooderp_{tag}_{stamp}.db"
        out_path = os.path.join(bdir, filename)
        # Ayni saniyede iki yedek alinirsa uzerine yazmamak icin sonek ekle
        counter = 1
        while os.path.exists(out_path):
            filename = f"wooderp_{tag}_{stamp}_{counter}.db"
            out_path = os.path.join(bdir, filename)
            counter += 1

        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(out_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        check = BackupService._verify_sqlite_file(out_path)
        if not check["integrity_ok"] or not check["fk_ok"]:
            try:
                os.remove(out_path)
            except OSError:
                pass
            raise ValidationError(t("sistem.backup_integrity_failed"))

        size_kb = round(os.path.getsize(out_path) / 1024, 1)
        AuditService.log(
            module="system",
            action="backup",
            entity_type="Database",
            entity_id=filename,
            summary=f"Tam SQLite yedeği sunucuya kaydedildi: {filename} ({size_kb} KB)",
            changes={"row_counts": check["row_counts"], "sequences": len(check["sequences"])},
        )
        db.session.commit()
        return {"filename": filename, "size_kb": size_kb}

    @staticmethod
    def save_safety_backup(tag: str = "safety") -> str | None:
        db_path = BackupService.get_db_path()
        if not db_path or not os.path.exists(db_path):
            return None
        bdir = BackupService._ensure_backup_dir()
        stamp = get_istanbul_naive().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(bdir, f"wooderp_{tag}_{stamp}.db")
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(out_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return os.path.basename(out_path)

    @staticmethod
    def prune_old_backups(prefix: str = "wooderp_auto_", keep_last: int = 14) -> list[str]:
        """Disk dolmasini onlemek icin eski otomatik yedekleri temizler (en yeni keep_last adet kalir)."""
        bdir = BackupService._ensure_backup_dir()
        matching = sorted(
            [
                f
                for f in os.listdir(bdir)
                if f.startswith(prefix) and f.endswith(".db") and os.path.isfile(os.path.join(bdir, f))
            ],
            reverse=True,
        )
        removed = []
        for fname in matching[max(0, keep_last):]:
            try:
                os.remove(os.path.join(bdir, fname))
                removed.append(fname)
            except OSError:
                continue
        return removed

    @staticmethod
    def get_saved_backup_bytes(filename: str) -> tuple[bytes, str]:
        path = BackupService._safe_saved_backup_path(filename)
        with open(path, "rb") as fh:
            return fh.read(), os.path.basename(path)

    @staticmethod
    def delete_saved_backup(filename: str) -> str:
        path = BackupService._safe_saved_backup_path(filename)
        clean = os.path.basename(path)
        os.remove(path)
        AuditService.log(
            module="system",
            action="delete",
            entity_type="DatabaseBackup",
            entity_id=clean,
            summary=f"Kayıtlı yedek dosyası silindi: {clean}",
        )
        db.session.commit()
        return clean

    @staticmethod
    def restore_saved_backup(filename: str) -> dict:
        path = BackupService._safe_saved_backup_path(filename)
        with open(path, "rb") as fh:
            raw = fh.read()
        return BackupService._restore_sqlite_bytes(raw, os.path.basename(path))

    @staticmethod
    def create_json_export_payload() -> tuple[dict, str]:
        db_path = BackupService.get_db_path()
        stamp = get_istanbul_naive().strftime("%Y%m%d_%H%M%S")
        filename = f"wooderp_snapshot_{stamp}.json"

        tables_data: dict[str, list[dict]] = {}
        engine = db.engine
        with engine.connect() as conn:
            for tbl in sorted(REQUIRED_TABLES):
                res = conn.exec_driver_sql(f'SELECT * FROM "{tbl}"')
                cols = list(res.keys())
                rows = []
                for row in res.fetchall():
                    rec = {}
                    for k, v in zip(cols, row):
                        rec[k] = v if v is None or isinstance(v, (int, float, str, bool)) else str(v)
                    rows.append(rec)
                tables_data[tbl] = rows

        body_json = json.dumps(tables_data, ensure_ascii=False, sort_keys=True)
        checksum = hashlib.sha256(body_json.encode("utf-8")).hexdigest()

        payload = {
            "app": "WoodERP",
            "schema_version": 2,
            "exported_at": get_istanbul_naive().isoformat(),
            "sha256": checksum,
            "note": "Tum benzersiz ID, firma_kodu ve document_sequence serileri dahildir.",
            "db_file": os.path.basename(db_path) if db_path else "memory",
            "tables": tables_data,
        }
        AuditService.log(
            module="system",
            action="backup",
            entity_type="SnapshotJSON",
            entity_id=filename,
            summary=f"Taşınabilir JSON yedeği dışa aktarıldı (Kontrol: {checksum[:12]}...)",
        )
        db.session.commit()
        return payload, filename

    @staticmethod
    def _restore_sqlite_bytes(raw: bytes, source_label: str) -> dict:
        db_path = BackupService.get_db_path()
        if not db_path:
            raise ValidationError(t("sistem.backup_sqlite_only"))

        if len(raw) < 100 or not raw.startswith(SQLITE_MAGIC):
            raise ValidationError(t("sistem.restore_invalid_sqlite"))

        fd, tmp_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            with open(tmp_path, "wb") as fh:
                fh.write(raw)

            check = BackupService._verify_sqlite_file(tmp_path)
            if check["missing_tables"]:
                raise ValidationError(
                    t("sistem.restore_missing_tables", tables=", ".join(check["missing_tables"]))
                )
            if not check["integrity_ok"] or not check["fk_ok"]:
                raise ValidationError(t("sistem.backup_integrity_failed"))

            # Geri yukleme oncesi mevcut veritabaninin guvenlik yedegini al.
            safety_file = BackupService.save_safety_backup("pre_restore")

            db.session.remove()
            db.engine.dispose()

            src = sqlite3.connect(tmp_path)
            dst = sqlite3.connect(db_path)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()

            # Geri yuklenen serilerin mevcut kayitlarla tam senkronize oldugunu dogrula.
            SequenceService.ensure_core_sequences()
            AuditService.log(
                module="system",
                action="restore_db",
                entity_type="Database",
                entity_id=os.path.basename(source_label),
                summary=f"Veritabanı yedekten geri yüklendi (güvenlik yedeği: {safety_file})",
                changes={"safety_backup": safety_file, "row_counts": check["row_counts"]},
            )
            db.session.commit()
            return {"safety_backup": safety_file, "check": check}
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    @staticmethod
    def restore_any_backup(file_storage) -> dict:
        """Yuklenen dosyanin uzantisina (.db veya .json) bakarak dogru geri yukleme yolunu secer."""
        if not file_storage or not getattr(file_storage, "filename", ""):
            raise ValidationError(t("sistem.restore_no_file"))
        lower = file_storage.filename.strip().lower()
        if lower.endswith(".json"):
            return BackupService.restore_json_backup(file_storage)
        if lower.endswith(".db"):
            return BackupService.restore_sqlite_backup(file_storage)
        # Uzanti belirsizse icerik imzasina gore karar ver
        head = file_storage.read(32)
        if hasattr(file_storage, "seek"):
            file_storage.seek(0)
        if head.startswith(SQLITE_MAGIC):
            return BackupService.restore_sqlite_backup(file_storage)
        if head.lstrip().startswith(b"{"):
            return BackupService.restore_json_backup(file_storage)
        raise ValidationError(t("sistem.restore_invalid_format"))

    @staticmethod
    def restore_sqlite_backup(file_storage) -> dict:
        if not file_storage or not getattr(file_storage, "filename", ""):
            raise ValidationError(t("sistem.restore_no_file"))
        return BackupService._restore_sqlite_bytes(file_storage.read(), file_storage.filename)

    @staticmethod
    def restore_json_backup(file_storage) -> dict:
        """SHA-256 dogrulamali WoodERP JSON yedeğini guvenli sekilde geri yukler."""
        db_path = BackupService.get_db_path()
        if not db_path:
            raise ValidationError(t("sistem.backup_sqlite_only"))
        if not file_storage or not getattr(file_storage, "filename", ""):
            raise ValidationError(t("sistem.restore_no_file"))

        try:
            raw_text = file_storage.read().decode("utf-8")
            payload = json.loads(raw_text)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValidationError(t("sistem.restore_invalid_json"))

        if not isinstance(payload, dict) or payload.get("app") != "WoodERP":
            raise ValidationError(t("sistem.restore_invalid_json"))

        tables_data = payload.get("tables")
        if not isinstance(tables_data, dict):
            raise ValidationError(t("sistem.restore_invalid_json"))

        missing = sorted(REQUIRED_TABLES - set(tables_data.keys()))
        if missing:
            raise ValidationError(
                t("sistem.restore_missing_tables", tables=", ".join(missing))
            )

        expected_sha = (payload.get("sha256") or "").strip().lower()
        body_json = json.dumps(tables_data, ensure_ascii=False, sort_keys=True)
        actual_sha = hashlib.sha256(body_json.encode("utf-8")).hexdigest().lower()
        if not expected_sha or expected_sha != actual_sha:
            raise ValidationError(t("sistem.restore_checksum_mismatch"))

        # Once gecici bir SQLite dosyasina yukleyip butunluk ve FK kontrolu yapalim.
        fd, tmp_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            # Mevcut veritabaninin semasini gecici dosyaya kopyala.
            src_schema = sqlite3.connect(db_path)
            dst_tmp = sqlite3.connect(tmp_path)
            try:
                src_schema.backup(dst_tmp)
            finally:
                dst_tmp.close()
                src_schema.close()

            conn = sqlite3.connect(tmp_path)
            try:
                cur = conn.cursor()
                cur.execute("PRAGMA foreign_keys=OFF")
                cur.execute("BEGIN")

                for tbl in reversed(_INSERT_ORDER):
                    cur.execute(f'DELETE FROM "{tbl}"')

                for tbl in _INSERT_ORDER:
                    rows = tables_data.get(tbl) or []
                    if not isinstance(rows, list):
                        raise ValidationError(t("sistem.restore_invalid_json"))
                    if not rows:
                        continue
                    cur.execute(f'PRAGMA table_info("{tbl}")')
                    valid_cols = {r[1] for r in cur.fetchall()}
                    cols = [c for c in rows[0].keys() if c in valid_cols]
                    if not cols:
                        continue
                    col_sql = ", ".join(f'"{c}"' for c in cols)
                    placeholders = ", ".join("?" for _ in cols)
                    values = [tuple(row.get(c) for c in cols) for row in rows if isinstance(row, dict)]
                    cur.executemany(
                        f'INSERT INTO "{tbl}" ({col_sql}) VALUES ({placeholders})',
                        values,
                    )

                conn.commit()
                cur.execute("PRAGMA foreign_keys=ON")
            except ValidationError:
                conn.rollback()
                raise
            except sqlite3.Error as exc:
                conn.rollback()
                raise ValidationError(f"{t('sistem.backup_integrity_failed')} ({exc})")
            finally:
                conn.close()

            check = BackupService._verify_sqlite_file(tmp_path)
            if not check["integrity_ok"] or not check["fk_ok"]:
                raise ValidationError(t("sistem.backup_integrity_failed"))

            with open(tmp_path, "rb") as fh:
                return BackupService._restore_sqlite_bytes(fh.read(), os.path.basename(file_storage.filename))
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

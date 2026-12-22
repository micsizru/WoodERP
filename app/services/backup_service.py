import hashlib
import json
import os
import sqlite3
import tempfile
from flask import current_app
from app.exceptions import ValidationError
from app.extensions import db
from app.i18n import t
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

SQLITE_MAGIC = b"SQLite format 3\x00"


class BackupService:
    """SQLite online backup API kullanarak tum benzersiz ID'leri ve numara serilerini %100 koruyan yedekleme servisi."""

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
        return bdir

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
            }

        info = BackupService._verify_sqlite_file(db_path)
        size_bytes = os.path.getsize(db_path)

        bdir = BackupService._ensure_backup_dir()
        saved = []
        for fname in sorted(os.listdir(bdir), reverse=True):
            if fname.endswith(".db"):
                fpath = os.path.join(bdir, fname)
                saved.append(
                    {
                        "filename": fname,
                        "size_kb": round(os.path.getsize(fpath) / 1024, 1),
                    }
                )

        info.update(
            {
                "available": True,
                "db_path": os.path.basename(db_path),
                "size_bytes": size_bytes,
                "size_kb": round(size_bytes / 1024, 1),
                "saved_backups": saved[:10],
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
                summary=f"Tam SQLite yedegi alindi ({round(len(data)/1024, 1)} KB, tum ID ve seriler korundu)",
                changes={"row_counts": check["row_counts"], "sequences": len(check["sequences"])},
            )
            db.session.commit()
            return data, filename
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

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
            summary=f"Tasinabilir JSON yedegi disa aktarildi (SHA256: {checksum[:12]}...)",
        )
        db.session.commit()
        return payload, filename

    @staticmethod
    def restore_sqlite_backup(file_storage) -> dict:
        db_path = BackupService.get_db_path()
        if not db_path:
            raise ValidationError(t("sistem.backup_sqlite_only"))

        if not file_storage or not getattr(file_storage, "filename", ""):
            raise ValidationError(t("sistem.restore_no_file"))

        raw = file_storage.read()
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
                entity_id=os.path.basename(file_storage.filename),
                summary=f"Veritabani yedekten geri yuklendi (guvenlik yedegi: {safety_file})",
                changes={"safety_backup": safety_file, "row_counts": check["row_counts"]},
            )
            db.session.commit()
            return {"safety_backup": safety_file, "check": check}
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

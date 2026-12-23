"""WoodERP – Otomatik SQLite Yedekleme Scripti.

PythonAnywhere ücretsiz planda 'Tasks' sekmesinden günde 1 kez çalıştırmak için:
    /home/KULLANICI/WoodERP/venv/bin/python /home/KULLANICI/WoodERP/scripts/auto_backup.py

Özellikler:
- WAL modu açıkken bile SQLite Online Backup API ile güvenli kopya alır.
- Bütünlük ve yabancı anahtar (FK) doğrulaması yapar.
- Disk dolmasın diye varsayılan olarak son 14 otomatik yedeği saklar.
"""

import argparse
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import create_app
from app.extensions import db
from app.services.audit_service import AuditService
from app.services.backup_service import BackupService


def main():
    parser = argparse.ArgumentParser(description="WoodERP otomatik SQLite yedekleme")
    parser.add_argument("--keep", type=int, default=14, help="Saklanacak otomatik yedek sayısı (varsayılan: 14)")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        filename = BackupService.save_safety_backup(tag="auto")
        if not filename:
            print("[!] Dosya tabanlı SQLite veritabanı bulunamadı, yedek alınamadı.")
            sys.exit(1)

        removed = BackupService.prune_old_backups(prefix="wooderp_auto_", keep_last=args.keep)
        AuditService.log(
            module="system",
            action="backup",
            entity_type="Database",
            entity_id=filename,
            summary=f"Otomatik günlük yedek alındı: {filename}",
            changes={"pruned_count": len(removed), "keep_last": args.keep},
        )
        db.session.commit()
        print(f"[+] Otomatik yedek alındı: {filename}")
        if removed:
            print(f"[i] Eski {len(removed)} otomatik yedek temizlendi.")


if __name__ == "__main__":
    main()

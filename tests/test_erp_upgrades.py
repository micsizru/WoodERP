from datetime import timedelta
from decimal import Decimal
import io
import json
import os
import pytest
from app import create_app
from app.exceptions import DuplicateReceiptError, ValidationError
from app.extensions import db
from app.models import AuditLog, DocumentSequence, Fis, MevcutStok, Partner, Product, StokBildirim
from app.services.analytics_service import AnalyticsService
from app.services.audit_service import AuditService
from app.services.backup_service import BackupService
from app.services.fis_service import FisService
from app.services.kartlar_service import KartlarService
from app.services.master_data_service import MasterDataService
from app.services.notification_service import NotificationService
from app.services.stok_service import StokService
from app.utils import istanbul_today


def test_json_backup_restore_and_checksum_and_saved_backup_ops(tmp_path):
    db_file = tmp_path / "live.db"
    backup_dir = tmp_path / "backups"

    class FileCfg:
        SECRET_KEY = "test-secret"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file.as_posix()}"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        TESTING = True
        WTF_CSRF_ENABLED = False
        BACKUP_DIR = str(backup_dir)

    app = create_app(FileCfg)
    with app.app_context():
        db.create_all()
        MasterDataService.ensure_defaults()
        c1 = KartlarService.add_kart("cari", {"firma_adi": "Yedek Koop 1"})
        f1 = KartlarService.add_kart("fabrika", {"firma_adi": "Yedek Fab 1"})
        fis_id = FisService.create_fis(
            {
                "sevk_eden_cari": "Yedek Koop 1",
                "cari_kodu": c1,
                "sevk_yeri_fabrika": "Yedek Fab 1",
                "fabrika_kodu": f1,
                "sevk_yeri_fis_no": "YD-001",
                "plaka_no": "78 YD 01",
                "kalemler": [
                    {"agac_cinsi": "Kayın Odun", "miktar": 10, "birim": "Ton", "birim_fiyat": 2000}
                ],
            }
        )

        # Ilk durumda backups/ bos olabilir ama JSON yedek audit log yazdigi icin fresh sayilir
        json_payload, _ = BackupService.create_json_export_payload()

        # Kayit disaridan degistirilsin -> geri yuklemede kaybolmali
        c2 = KartlarService.add_kart("cari", {"firma_adi": "Gecici Koop 2"})
        assert Partner.query.filter_by(firma_kodu=c2).first() is not None

        class DummyJson:
            def __init__(self, obj, name="snap.json"):
                self.filename = name
                self._raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")

            def read(self):
                return self._raw

        # Bozuk checksum reddedilmeli
        tampered = json.loads(json.dumps(json_payload))
        tampered["tables"]["business_partner"].append(tampered["tables"]["business_partner"][0])
        with pytest.raises(ValidationError):
            BackupService.restore_json_backup(DummyJson(tampered))

        # Gecerli JSON yedegi geri yuklenmeli
        res = BackupService.restore_json_backup(DummyJson(json_payload))
        assert res["safety_backup"] is not None
        assert Partner.query.filter_by(firma_kodu=c1).first() is not None
        assert Partner.query.filter_by(firma_kodu=c2).first() is None
        assert db.session.get(Fis, fis_id) is not None
        assert db.session.get(DocumentSequence, "CARI").last_number == 1

        # Kayitli yedek path traversal engellenmeli
        with pytest.raises(ValidationError):
            BackupService.get_saved_backup_bytes("../live.db")
        with pytest.raises(ValidationError):
            BackupService.delete_saved_backup("../../etc/passwd.db")

        # Kayitli yedek indir, geri yukle, sil + prune
        saved_name = res["safety_backup"]
        raw_bytes, dl_name = BackupService.get_saved_backup_bytes(saved_name)
        assert dl_name == saved_name and len(raw_bytes) > 1000
        BackupService.delete_saved_backup(saved_name)
        assert not os.path.exists(backup_dir / saved_name)

        # Auto backup prune testi
        for i in range(4):
            p = backup_dir / f"wooderp_auto_2026010{i}_000000.db"
            p.write_bytes(b"x")
        removed = BackupService.prune_old_backups(prefix="wooderp_auto_", keep_last=2)
        assert len(removed) == 2

        # Sunucuya kaydet (backups/ klasorune yazar, indirme dondurmez)
        disk_res = BackupService.save_sqlite_backup_to_disk(tag="manual")
        assert (backup_dir / disk_res["filename"]).exists()
        # Tek panel restore_any_backup hem .json hem .db kabul etmeli
        any_res = BackupService.restore_any_backup(DummyJson(json_payload, "any.json"))
        assert any_res["safety_backup"] is not None

        db.session.remove()
        db.engine.dispose()


def test_unit_aware_stock_threshold_never_mixes_units(app):
    MasterDataService.ensure_defaults()
    c1 = KartlarService.add_kart("cari", {"firma_adi": "Birim Koop"})
    prod = Product.query.filter_by(name="Kayın Odun").first()
    # Kayin Odun varsayilan birimi Ton, min_stock_level = 60 Ton
    assert prod.default_unit == "Ton"
    assert prod.min_stock_level == Decimal("60.0000")

    # 20 m³ ekle (min_stok yok). 20 < 60 olmasina ragmen m³ != Ton oldugu icin kritik OLMAMALI!
    s_m3 = MevcutStok(
        cari_kodu=c1,
        product_id=prod.id,
        kalem="Kayın Odun",
        miktar=Decimal("20.0000"),
        birim="m³",
        min_stok=None,
    )
    # 500 Kg ekle (min_stok yok). 500 >= 60 oldugu icin degil, Kg != Ton oldugu icin esik uygulanmamali!
    s_kg = MevcutStok(
        cari_kodu=c1,
        product_id=prod.id,
        kalem="Kayın Odun",
        miktar=Decimal("500.0000"),
        birim="Kg",
        min_stok=None,
    )
    # 30 Ton ekle (Ton == Ton -> 30 < 60 -> KRITIK olmali!)
    s_ton = MevcutStok(
        cari_kodu=c1,
        product_id=prod.id,
        kalem="Kayın Odun",
        miktar=Decimal("30.0000"),
        birim="Ton",
        min_stok=None,
    )
    db.session.add_all([s_m3, s_kg, s_ton])
    db.session.commit()

    health_by_id = {h["id"]: h for h in AnalyticsService.get_inventory_health()}
    assert health_by_id[s_m3.id]["min_stok"] == 0.0
    assert health_by_id[s_m3.id]["min_stock_unit_mismatch"] is True
    assert health_by_id[s_m3.id]["status"] == "idle"
    assert health_by_id[s_kg.id]["min_stok"] == 0.0
    assert health_by_id[s_kg.id]["min_stock_unit_mismatch"] is True
    assert health_by_id[s_ton.id]["min_stok"] == 60.0
    assert health_by_id[s_ton.id]["status"] == "critical"

    # NotificationService SQL sorgusu da ayni sonucu vermeli (yalnizca s_ton kritik = 1)
    assert NotificationService._count_critical_stocks() == 1


def test_duplicate_receipt_requires_explicit_confirmation(client):
    c1 = KartlarService.add_kart("cari", {"firma_adi": "Dup Koop"})
    f1 = KartlarService.add_kart("fabrika", {"firma_adi": "Dup Fab"})
    payload = {
        "sevk_eden_cari": "Dup Koop",
        "cari_kodu": c1,
        "sevk_yeri_fabrika": "Dup Fab",
        "fabrika_kodu": f1,
        "sevk_yeri_fis_no": "KNT-999",
        "plaka_no": "78 DP 01",
        "kalemler": [{"agac_cinsi": "Kayın Odun", "miktar": 5, "birim": "Ton", "birim_fiyat": 1000}],
    }
    first = client.post("/yeni_fis", json=payload)
    assert first.status_code == 200

    # Ayni fis no onaysiz -> HTTP 409
    dup_resp = client.post("/yeni_fis", json=payload)
    assert dup_resp.status_code == 409
    data = dup_resp.get_json()
    assert data["duplicate_warning"] is True
    assert data["existing"]["sevk_yeri_fis_no"] == "KNT-999"

    # Acik onay ile -> HTTP 200
    payload["confirm_duplicate"] = True
    confirmed = client.post("/yeni_fis", json=payload)
    assert confirmed.status_code == 200

    # Servis katmaninda da DuplicateReceiptError firlatilmali
    payload_no_confirm = {**payload, "confirm_duplicate": False}
    with pytest.raises(DuplicateReceiptError):
        FisService.create_fis(payload_no_confirm)


def test_bulk_stock_and_bulk_receipt_actions(client):
    c1 = KartlarService.add_kart("cari", {"firma_adi": "Toplu Koop"})
    f1 = KartlarService.add_kart("fabrika", {"firma_adi": "Toplu Fab"})
    db.session.add(MevcutStok(cari_kodu=c1, kalem="Kayın Odun", birim="Ton", miktar=Decimal("100.0000")))
    db.session.commit()

    fis_ids = []
    for i in range(3):
        fis_ids.append(
            FisService.create_fis(
                {
                    "sevk_eden_cari": "Toplu Koop",
                    "cari_kodu": c1,
                    "sevk_yeri_fabrika": "Toplu Fab",
                    "fabrika_kodu": f1,
                    "sevk_yeri_fis_no": f"BLK-{i}",
                    "plaka_no": "78 BK 01",
                    "kalemler": [
                        {"agac_cinsi": "Kayın Odun", "miktar": 10, "birim": "Ton", "birim_fiyat": 1000}
                    ],
                }
            )
        )

    notifs = StokBildirim.query.order_by(StokBildirim.id.asc()).all()
    assert len(notifs) == 3

    # Ilk 2 tanesini toplu onayla, 3.'yu reddet
    r1 = client.post(
        "/stok_toplu_islem",
        data={"action": "approve", "bildirim_ids": [str(notifs[0].id), str(notifs[1].id)], "tab": "bekleyen"},
        follow_redirects=False,
    )
    assert r1.status_code == 302
    assert MevcutStok.query.filter_by(cari_kodu=c1, kalem="Kayın Odun").first().miktar == Decimal("80.0000")

    client.post(
        "/stok_toplu_islem",
        data={"action": "reject", "bildirim_ids": [str(notifs[2].id)], "tab": "bekleyen"},
        follow_redirects=False,
    )
    assert db.session.get(StokBildirim, notifs[2].id).durum == "reddedildi"

    # Secili fisleri Excel'e aktar
    xl = client.post("/api/fisler_secili_excel", json={"ids": fis_ids[:2]})
    assert xl.status_code == 200
    assert len(xl.get_json()["data"]) == 2

    # Toplu arsivle & geri yukle
    client.post("/fis_toplu_islem", data={"action": "archive", "fis_ids": [str(fis_ids[0]), str(fis_ids[1])]})
    assert db.session.get(Fis, fis_ids[0]).aktif_mi is False
    assert db.session.get(Fis, fis_ids[1]).aktif_mi is False
    assert db.session.get(Fis, fis_ids[2]).aktif_mi is True

    client.post("/fis_toplu_islem", data={"action": "restore", "arsiv": "1", "fis_ids": [str(fis_ids[0])]})
    assert db.session.get(Fis, fis_ids[0]).aktif_mi is True


def test_excel_exports_and_imports_and_copy_receipt(client):
    MasterDataService.ensure_defaults()
    # Kart import (1 yeni + 1 duplikat + 1 hatali bos isim)
    res_k = client.post(
        "/api/import/kartlar",
        json={
            "tur": "cari",
            "rows": [
                {"firma_adi": "Import Koop", "telefon_no": "0555 111 22 33"},
                {"firma_adi": "Import Koop"},
                {"firma_adi": "  "},
            ],
        },
    )
    assert res_k.status_code == 200
    kd = res_k.get_json()
    assert kd["created"] == 1
    assert len(kd["skipped"]) == 1
    assert len(kd["errors"]) == 1
    c_code = kd["created_codes"][0]

    # Stok import (kod ve ad ile + hatali cari)
    res_s = client.post(
        "/api/import/stok",
        json={
            "rows": [
                {"cari": c_code, "kalem": "Kayın Odun", "miktar": "40,5", "birim": "Ton", "min_stok": "10"},
                {"cari": "Import Koop", "kalem": "Kayın Odun", "miktar": "9,5", "birim": "Ton"},
                {"cari": "YOK-BOYLE", "kalem": "Çam Odun", "miktar": "5", "birim": "Ton"},
            ]
        },
    )
    assert res_s.status_code == 200
    sd = res_s.get_json()
    assert sd["created"] == 1
    assert sd["updated"] == 1
    assert len(sd["errors"]) == 1
    assert MevcutStok.query.filter_by(cari_kodu=c_code, kalem="Kayın Odun").first().miktar == Decimal("50.0000")

    # Excel ciktilari
    assert client.get("/api/mevcut_stok_excel").status_code == 200
    assert len(client.get("/api/mevcut_stok_excel").get_json()["data"]) == 1
    assert len(client.get("/api/stok_hareket_excel").get_json()["data"]) == 2

    # Fis kopyalama & Rusca quick search
    f1 = KartlarService.add_kart("fabrika", {"firma_adi": "Copy Fab"})
    fis_id = FisService.create_fis(
        {
            "tarih": (istanbul_today() - timedelta(days=5)).isoformat(),
            "sevk_eden_cari": "Import Koop",
            "cari_kodu": c_code,
            "sevk_yeri_fabrika": "Copy Fab",
            "fabrika_kodu": f1,
            "sevk_yeri_fis_no": "CPY-123",
            "plaka_no": "78 CP 99",
            "kalemler": [
                {"agac_cinsi": "Kayın Odun", "cap": "15 üstü", "miktar": 12, "birim": "Ton", "birim_fiyat": 2500}
            ],
        }
    )
    copy_page = client.get(f"/yeni_fis?kopya={fis_id}")
    assert copy_page.status_code == 200
    copy_html = copy_page.get_data(as_text=True)
    assert "78 CP 99" in copy_html
    assert "CPY-123" not in copy_html  # Dis fis no kopyalanmamali!

    # Rusca quick search sabit Turkce metin icermemeli
    client.get("/set-lang/ru")
    qs_ru = client.get("/api/quick_search?q=Copy").get_json()["results"]
    assert qs_ru
    assert "Завод" in qs_ru[0]["subtitle"]

    # Insan dostu Audit Log formatlayicisi
    log = AuditLog.query.filter_by(module="fis", action="create").first()
    formatted = AuditService.format_changes_for_humans(log.changes_json)
    assert formatted
    assert AuditService.get_module_label("fis") != "fis"
    assert AuditService.get_action_label("create") != "create"

    # Fis detay & PDF ciktisinda ic sistem kodlari (C-xxx, F-xxx, admin) disariya gizli olmali
    detay_html = client.get(f"/fis_detay/{fis_id}").get_data(as_text=True)
    assert "erp-action-bar no-print" in detay_html
    assert f'badge bg-secondary ms-1 no-print" style="font-size:0.7rem;">{c_code}</span>' in detay_html
    assert f'badge bg-secondary ms-1 no-print" style="font-size:0.7rem;">{f1}</span>' in detay_html
    pdf_html = client.get(f"/tek_fis_pdf/{fis_id}").get_data(as_text=True)
    assert "admin" not in pdf_html
    assert f"(#{fis_id})" not in pdf_html

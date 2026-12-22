from decimal import Decimal
import io
import os
from app import create_app
from app.extensions import db
from app.models import AuditLog, DocumentSequence, MevcutStok, Partner, Product
from app.services.analytics_service import AnalyticsService
from app.services.backup_service import BackupService
from app.services.fis_service import FisService
from app.services.kartlar_service import KartlarService
from app.services.master_data_service import MasterDataService
from app.services.sequence_service import SequenceService
from app.utils import istanbul_today


def test_master_data_defaults_and_product_crud(app):
    MasterDataService.ensure_defaults()
    assert Product.query.count() == 12
    assert "Kayın Odun" in MasterDataService.get_active_product_names()

    p = MasterDataService.create_product(
        {
            "name": "Ladin Tomruk",
            "category": "Odun / Tomruk",
            "default_unit": "m³",
            "default_price": "3500,50",
            "min_stock_level": "20",
        }
    )
    assert p.code.startswith("MAT-")
    assert p.default_price == Decimal("3500.50")

    MasterDataService.toggle_product_status(p.id)
    assert p.is_active is False
    MasterDataService.toggle_product_status(p.id)
    assert p.is_active is True

    logs = AuditLog.query.filter_by(module="master_data", entity_id=p.code).all()
    assert {l.action for l in logs} == {"create", "archive", "restore"}


def test_abc_pareto_and_inventory_health(app):
    c1 = KartlarService.add_kart("cari", {"firma_adi": "Koop Alpha"})
    c2 = KartlarService.add_kart("cari", {"firma_adi": "Koop Beta"})
    f1 = KartlarService.add_kart("fabrika", {"firma_adi": "Fab Alpha"})
    MasterDataService.ensure_defaults()

    bugun = istanbul_today().isoformat()
    # A class ~85% Kayın, B/C class ~15%
    FisService.create_fis(
        {
            "tarih": bugun,
            "sevk_eden_cari": "Koop Alpha",
            "cari_kodu": c1,
            "sevk_yeri_fabrika": "Fab Alpha",
            "fabrika_kodu": f1,
            "sevk_yeri_fis_no": "A-1",
            "plaka_no": "78 AA 1",
            "kalemler": [
                {"agac_cinsi": "Kayın Odun", "miktar": 100, "birim": "Ton", "birim_fiyat": 1000},
                {"agac_cinsi": "Meşe Odun", "miktar": 12, "birim": "Ton", "birim_fiyat": 1000},
                {"agac_cinsi": "Ihlamur", "miktar": 3, "birim": "m³", "birim_fiyat": 1000},
            ],
        }
    )

    abc = AnalyticsService.get_abc_analysis("product")
    assert abc["total_volume"] == 115000.0
    assert abc["rows"][0]["abc_class"] == "A"
    assert abc["rows"][-1]["cumulative_pct"] == 100.0

    # Stok saglik: Kayın Odun = 20 Ton (< 60 min_stock_level) -> critical
    prod_kayin = Product.query.filter_by(name="Kayın Odun").first()
    db.session.add(
        MevcutStok(
            cari_kodu=c1,
            product_id=prod_kayin.id,
            kalem="Kayın Odun",
            miktar=Decimal("20.0000"),
            birim="Ton",
        )
    )
    db.session.add(
        MevcutStok(
            cari_kodu=c2,
            kalem="Kestane Odun",
            miktar=Decimal("200.0000"),
            birim="Ton",
        )
    )
    db.session.commit()

    health = AnalyticsService.get_inventory_health()
    by_name = {i["kalem"]: i for i in health}
    assert by_name["Kayın Odun"]["status"] == "critical"
    assert by_name["Kayın Odun"]["days_of_supply"] == 6.0


def test_duplicate_receipt_warning_and_quick_search_and_partner_detail(client):
    c1 = KartlarService.add_kart("cari", {"firma_adi": "OrmanKoop X"})
    f1 = KartlarService.add_kart("fabrika", {"firma_adi": "Entegre Y"})
    fis_id = FisService.create_fis(
        {
            "sevk_eden_cari": "OrmanKoop X",
            "cari_kodu": c1,
            "sevk_yeri_fabrika": "Entegre Y",
            "fabrika_kodu": f1,
            "sevk_yeri_fis_no": "KNT-777",
            "plaka_no": "34 XYZ 99",
            "kalemler": [{"agac_cinsi": "Kayın Odun", "miktar": 10, "birim": "Ton", "birim_fiyat": 2000}],
        }
    )

    dup = client.get(f"/api/fis_no_kontrol?fis_no=KNT-777&fabrika_kodu={f1}")
    assert dup.get_json()["duplicate"] is True

    not_dup = client.get(f"/api/fis_no_kontrol?fis_no=KNT-777&fabrika_kodu={f1}&exclude_id={fis_id}")
    assert not_dup.get_json()["duplicate"] is False

    qs = client.get("/api/quick_search?q=KNT-777")
    assert any("34 XYZ 99" in r["title"] for r in qs.get_json()["results"])

    detail = client.get(f"/kart/{c1}")
    assert detail.status_code == 200
    assert "OrmanKoop X" in detail.get_data(as_text=True)

    # Excel dosya adi temizligi
    excel = client.get(f"/tek_fis_excel/{fis_id}")
    assert excel.status_code == 200
    assert "SVK-" in excel.get_json()["filename"]


def test_sqlite_backup_and_restore_preserves_unique_ids_and_sequences(tmp_path):
    db_file = tmp_path / "test_live.db"
    backup_dir = tmp_path / "backups"

    class FileTestConfig:
        SECRET_KEY = "test-file-key"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file.as_posix()}"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        TESTING = True
        WTF_CSRF_ENABLED = False
        BACKUP_DIR = str(backup_dir)

    app = create_app(FileTestConfig)
    with app.app_context():
        db.create_all()
        MasterDataService.ensure_defaults()
        c1 = KartlarService.add_kart("cari", {"firma_adi": "Korunan Koop 1"})
        c2 = KartlarService.add_kart("cari", {"firma_adi": "Korunan Koop 2"})
        KartlarService.delete_kart("cari", c1)

        backup_bytes, bname = BackupService.create_sqlite_backup_bytes()
        assert bname.endswith(".db")
        assert len(backup_bytes) > 1000

        # Yeni kayit ekleyip sonrasinda geri yukleyelim
        c3 = KartlarService.add_kart("cari", {"firma_adi": "Gecici Koop 3"})
        assert c3 == "C-003"

        json_payload, jname = BackupService.create_json_export_payload()
        assert jname.endswith(".json")
        assert len(json_payload["sha256"]) == 64

        class DummyUpload:
            filename = "restore_test.db"

            def __init__(self, data):
                self._buf = io.BytesIO(data)

            def read(self):
                return self._buf.read()

        res = BackupService.restore_sqlite_backup(DummyUpload(backup_bytes))
        assert res["safety_backup"] is not None
        assert os.path.exists(backup_dir / res["safety_backup"])

        # Geri yukleme sonrasi C-001 ve C-002 aynen korunmali, C-003 olmamali, yeni kod C-003'ten devam etmeli!
        assert Partner.query.filter_by(firma_kodu=c1).first() is not None
        assert Partner.query.filter_by(firma_kodu=c2).first() is not None
        assert Partner.query.filter_by(firma_kodu="C-003").first() is None
        seq = db.session.get(DocumentSequence, "CARI")
        assert seq.last_number == 2
        assert SequenceService.next_code("CARI") == "C-003"
        assert BackupService.get_database_health()["journal_mode"].lower() == "wal"

        db.session.remove()
        db.engine.dispose()


def test_general_notifications_digest_199_pending_stock_as_single_notification(client):
    from app.models import StokBildirim, SystemNotification
    from app.services.notification_service import NotificationService

    c1 = KartlarService.add_kart("cari", {"firma_adi": "Toplu Test Koop"})
    for _ in range(199):
        db.session.add(
            StokBildirim(
                tip="dusum",
                cari_kodu=c1,
                kalem="Kayın Odun",
                islem_miktari=Decimal("1.0000"),
                birim="Ton",
                durum="bekliyor",
            )
        )
    db.session.commit()

    unread, items = NotificationService.get_header_payload()
    assert unread == 1
    assert len(items) == 1
    assert "199" in items[0]["message"]
    assert SystemNotification.query.filter_by(key="pending_stock_approvals").count() == 1

    # Okundu isaretleyince ust bar rozeti 0 olur, ama Stoklar bekleyen sayisi 199 kalir.
    res = client.post(f"/bildirim/okundu/{items[0]['id']}", follow_redirects=False)
    assert res.status_code == 302
    assert "/stoklar?tab=bekleyen" in res.headers["Location"]

    unread_after, _ = NotificationService.get_header_payload()
    assert unread_after == 0
    assert StokBildirim.query.filter_by(durum="bekliyor").count() == 199


def test_reports_no_year_cap_and_qs_multi_filters(client):
    c1 = KartlarService.add_kart("cari", {"firma_adi": "Koop Bir"})
    c2 = KartlarService.add_kart("cari", {"firma_adi": "Koop Iki"})
    c3 = KartlarService.add_kart("cari", {"firma_adi": "Koop Uc"})
    f1 = KartlarService.add_kart("fabrika", {"firma_adi": "Fab X"})
    f2 = KartlarService.add_kart("fabrika", {"firma_adi": "Fab Y"})

    bugun = istanbul_today()
    sekiz_yil_once = bugun.replace(year=bugun.year - 8).isoformat()

    FisService.create_fis(
        {
            "tarih": sekiz_yil_once,
            "sevk_eden_cari": "Koop Bir",
            "cari_kodu": c1,
            "sevk_yeri_fabrika": "Fab X",
            "fabrika_kodu": f1,
            "sevk_yeri_fis_no": "OLD-8Y",
            "plaka_no": "78 OLD 01",
            "kalemler": [
                {"agac_cinsi": "Kayın Odun", "cap": "6-15cm arası", "miktar": 10, "birim": "Ton", "birim_fiyat": 1000}
            ],
        }
    )
    FisService.create_fis(
        {
            "tarih": bugun.isoformat(),
            "sevk_eden_cari": "Koop Iki",
            "cari_kodu": c2,
            "sevk_yeri_fabrika": "Fab Y",
            "fabrika_kodu": f2,
            "sevk_yeri_fis_no": "NEW-01",
            "plaka_no": "34 NEW 02",
            "kalemler": [
                {
                    "agac_cinsi": "Çam Odun",
                    "cap": "15 üstü",
                    "miktar": 25,
                    "birim": "Ster",
                    "birim_fiyat": 500,
                    "stok_disi_birak": True,
                }
            ],
        }
    )
    FisService.create_fis(
        {
            "tarih": bugun.isoformat(),
            "sevk_eden_cari": "Koop Uc",
            "cari_kodu": c3,
            "sevk_yeri_fabrika": "Fab X",
            "fabrika_kodu": f1,
            "sevk_yeri_fis_no": "EXCL-01",
            "plaka_no": "06 EX 03",
            "kalemler": [
                {"agac_cinsi": "Meşe Odun", "cap": "6cm altı", "miktar": 5, "birim": "m³", "birim_fiyat": 4000}
            ],
        }
    )

    # 1) "tumu" artik 5 yil ile sinirlanmaz: 8 yil onceki fis dahil tumu gelir
    payload_all = client.get("/rapor_indir?filtre=tumu").get_json()
    assert payload_all["range_capped"] is False
    assert payload_all["period"]["start"] is None
    assert payload_all["filename"] == "WoodERP_Rapor_Tumu.xlsx"
    assert len(payload_all["data"]) == 3
    assert any(r["Sevkiyat Fiş No"] == "OLD-8Y" for r in payload_all["data"])

    # 2) Coklu cari secimi + yeni 2 sutunlu Report Builder + /api/rapor_ozet canli ozeti
    res_multi = client.get(f"/raporlar?cari_kodu={c1}&cari_kodu={c2}&sort=total_desc")
    assert res_multi.status_code == 200
    html = res_multi.get_data(as_text=True)
    assert 'id="rbActiveCountBadge">2</span>' in html
    assert 'id="rbExcelBtn"' in html
    assert 'id="rbPreviewBtn"' in html
    assert "raporFilterDrawer" not in html

    ozet = client.get(f"/api/rapor_ozet?cari_kodu={c1}&cari_kodu={c2}&sort=total_desc").get_json()
    assert ozet["total_rows"] == 2
    assert ozet["total_fis"] == 2
    assert ozet["active_filter_count"] == 2
    assert len(ozet["sample_rows"]) == 2
    assert ozet["sample_rows"][0]["toplam_tutar"] == 12500.0
    assert ozet["sample_rows"][1]["toplam_tutar"] == 10000.0

    # 3) Urun + stok durumu + tutar araligi + arama kombinasyonu
    res_stok_disi = client.get("/rapor_indir?stok_durumu=stok_disi&agac_cinsi=Çam+Odun&birim=Ster").get_json()
    assert len(res_stok_disi["data"]) == 1
    assert res_stok_disi["data"][0]["Sevkiyat Fiş No"] == "NEW-01"

    res_amt = client.get("/rapor_indir?min_tutar=15000&max_tutar=25000").get_json()
    assert len(res_amt["data"]) == 1
    assert res_amt["data"][0]["Sevkiyat Fiş No"] == "EXCL-01"

    res_pdf = client.get(f"/rapor_indir_pdf?cari_kodu={c1}&agac_cinsi=Kayın+Odun")
    assert res_pdf.status_code == 200
    pdf_html = res_pdf.get_data(as_text=True)
    assert "Tüm Zamanlar" in pdf_html
    assert "Koop Bir" in pdf_html

    # 4) Gecersiz tutar araligi 400 dondurur
    bad = client.get("/rapor_indir?min_tutar=500&max_tutar=100")
    assert bad.status_code == 400



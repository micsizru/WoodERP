from datetime import date
import pytest
from app.exceptions import ValidationError
from app.extensions import db
from app.models import Partner
from app.services.fis_service import FisService
from app.services.kartlar_service import KartlarService
from app.utils import istanbul_today, sanitize_excel_cell, sanitize_filename, tarih_araligi_hesapla, yeni_firma_kodu_uret


def test_yeni_firma_kodu_uret_beyond_999(app):
    db.session.add(Partner(firma_kodu="C-999", partner_type="cari", firma_adi="Eski 999", aktif_mi=True))
    db.session.add(Partner(firma_kodu="C-1000", partner_type="cari", firma_adi="Eski 1000", aktif_mi=True))
    db.session.commit()

    assert yeni_firma_kodu_uret("cari") == "C-1001"


def test_partner_codes_never_reused_after_archive(app):
    k1 = KartlarService.add_kart("cari", {"firma_adi": "İlk Koop"})
    assert k1 == "C-001"
    KartlarService.delete_kart("cari", k1)
    k2 = KartlarService.add_kart("cari", {"firma_adi": "İkinci Koop"})
    assert k2 == "C-002"

    # Arşivden geri yüklenebilmeli
    KartlarService.restore_kart("cari", k1)
    restored = Partner.query.filter_by(firma_kodu=k1).first()
    assert restored.aktif_mi is True


def test_get_all_hacimler_excludes_archived_fis(app):
    db.session.add(Partner(firma_kodu="C-001", partner_type="cari", firma_adi="Koop 1", aktif_mi=True))
    db.session.add(Partner(firma_kodu="F-001", partner_type="fabrika", firma_adi="Fab 1", aktif_mi=True))
    db.session.commit()

    bugun = istanbul_today().isoformat()
    FisService.create_fis(
        {
            "tarih": bugun,
            "sevk_eden_cari": "Koop 1",
            "cari_kodu": "C-001",
            "sevk_yeri_fabrika": "Fab 1",
            "fabrika_kodu": "F-001",
            "sevk_yeri_fis_no": "1",
            "plaka_no": "78 AA 1",
            "kalemler": [{"agac_cinsi": "Kayın Odun", "miktar": 10, "birim": "Ton", "birim_fiyat": 100}],
        }
    )
    f2 = FisService.create_fis(
        {
            "tarih": bugun,
            "sevk_eden_cari": "Koop 1",
            "cari_kodu": "C-001",
            "sevk_yeri_fabrika": "Fab 1",
            "fabrika_kodu": "F-001",
            "sevk_yeri_fis_no": "2",
            "plaka_no": "78 AA 2",
            "kalemler": [{"agac_cinsi": "Kayın Odun", "miktar": 5, "birim": "Ton", "birim_fiyat": 100}],
        }
    )
    FisService.archive_fis(f2)

    hacimler = KartlarService.get_all_hacimler("cari")
    assert hacimler["C-001"]["tum"] == 1000.0
    assert hacimler["C-001"]["bu_ay"] == 1000.0
    assert hacimler["C-001"]["son_30"] == 1000.0
    assert hacimler["C-001"]["fis_sayisi"] == 1


def test_weekly_date_range_covers_start_of_month_and_validates_bad_filters():
    b1, s1 = tarih_araligi_hesapla("hafta_2026_05_1")
    assert b1 == date(2026, 5, 1)
    assert s1 == date(2026, 5, 3)

    b2, s2 = tarih_araligi_hesapla("hafta_2026_05_2")
    assert b2 == date(2026, 5, 4)
    assert s2 == date(2026, 5, 10)

    for bad in ["yil_abc", "ay_2026_13", "hafta_2026_05_99", "bilinmeyen_filtre"]:
        with pytest.raises(ValidationError):
            tarih_araligi_hesapla(bad)


def test_sanitize_excel_cell_and_filename():
    assert sanitize_excel_cell("=CMD('calc')") == "'=CMD('calc')"
    assert sanitize_excel_cell("+123") == "'+123"
    assert sanitize_excel_cell("-123") == "'-123"
    assert sanitize_excel_cell("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_excel_cell("Normal Firma") == "Normal Firma"

    assert "/" not in sanitize_filename("A/B:C*D? Orman Şti.")
    assert ":" not in sanitize_filename("A/B:C*D? Orman Şti.")

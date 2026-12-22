from datetime import timedelta
from decimal import Decimal
import pytest
from app.exceptions import ValidationError
from app.extensions import db
from app.models import Fis, GelecekStok, MevcutStok, Partner, StockLedgerEntry, StokBildirim
from app.services.fis_service import FisService
from app.services.stok_service import StokService
from app.utils import istanbul_today


def _seed_cari_fabrika():
    c = Partner(firma_kodu="C-001", partner_type="cari", firma_adi="Test Kooperatif", aktif_mi=True)
    f = Partner(firma_kodu="F-001", partner_type="fabrika", firma_adi="Test Fabrika", aktif_mi=True)
    db.session.add_all([c, f])
    db.session.commit()


def test_gelecek_stok_approval_preserves_audit_and_marks_delivered(app):
    _seed_cari_fabrika()
    g = GelecekStok(
        cari_kodu="C-001",
        kalem="Kayın Odun",
        miktar=Decimal("30.0000"),
        birim="Ton",
        teslim_tarihi=istanbul_today() - timedelta(days=1),
        durum="bekliyor",
    )
    db.session.add(g)
    db.session.commit()

    StokService.process_future_stocks()
    bildirim = StokBildirim.query.filter_by(gelecek_stok_id=g.id).first()
    assert bildirim is not None
    assert bildirim.durum == "bekliyor"

    assert StokService.approve_notification(bildirim.id, note="Kantar onayli") is True

    db.session.refresh(g)
    db.session.refresh(bildirim)
    assert g.durum == "teslim_alindi"
    assert bildirim.durum == "onaylandi"
    assert bildirim.uygulanan_miktar == Decimal("30.0000")
    assert bildirim.processed_by == "admin"
    assert bildirim.processed_at is not None

    mevcut = MevcutStok.query.filter_by(cari_kodu="C-001", kalem="Kayın Odun", birim="Ton").first()
    assert mevcut is not None
    assert mevcut.miktar == Decimal("30.0000")

    mov = StockLedgerEntry.query.filter_by(movement_type="delivery_in").first()
    assert mov is not None
    assert mov.qty_change == Decimal("30.0000")


def test_zero_clamp_prevents_phantom_stock_inflation_on_edit(app):
    _seed_cari_fabrika()
    db.session.add(MevcutStok(cari_kodu="C-001", kalem="Çam Odun", miktar=Decimal("5.0000"), birim="Ton"))
    db.session.commit()

    fis_id = FisService.create_fis(
        {
            "sevk_eden_cari": "Test Kooperatif",
            "cari_kodu": "C-001",
            "sevk_yeri_fabrika": "Test Fabrika",
            "fabrika_kodu": "F-001",
            "sevk_yeri_fis_no": "F-100",
            "plaka_no": "78 AB 100",
            "kalemler": [
                {"agac_cinsi": "Çam Odun", "cap": "15 üstü", "miktar": 20, "birim": "Ton", "birim_fiyat": 1000}
            ],
        }
    )

    b1 = StokBildirim.query.filter_by(fis_id=fis_id).first()
    StokService.approve_notification(b1.id)

    mevcut = MevcutStok.query.filter_by(cari_kodu="C-001", kalem="Çam Odun", birim="Ton").first()
    assert mevcut.miktar == Decimal("0.0000")
    assert b1.uygulanan_miktar == Decimal("5.0000")

    # Fiş 20 Ton -> 2 Ton olarak düzenleniyor
    FisService.update_fis(
        fis_id,
        {
            "sevk_eden_cari": "Test Kooperatif",
            "cari_kodu": "C-001",
            "sevk_yeri_fabrika": "Test Fabrika",
            "fabrika_kodu": "F-001",
            "sevk_yeri_fis_no": "F-100",
            "plaka_no": "78 AB 100",
            "kalemler": [
                {"agac_cinsi": "Çam Odun", "cap": "15 üstü", "miktar": 2, "birim": "Ton", "birim_fiyat": 1000}
            ],
        },
    )
    # Geri alımda yalnızca fiilen düşülen 5.0 ton geri gelmiş olmalı
    assert mevcut.miktar == Decimal("5.0000")

    b2 = StokBildirim.query.filter_by(fis_id=fis_id).first()
    StokService.approve_notification(b2.id)
    assert mevcut.miktar == Decimal("3.0000")  # 18.0 değil!


def test_zero_stock_delete_does_not_create_phantom_stock(app):
    _seed_cari_fabrika()
    fis_id = FisService.create_fis(
        {
            "sevk_eden_cari": "Test Kooperatif",
            "cari_kodu": "C-001",
            "sevk_yeri_fabrika": "Test Fabrika",
            "fabrika_kodu": "F-001",
            "sevk_yeri_fis_no": "F-101",
            "plaka_no": "78 AB 101",
            "kalemler": [
                {"agac_cinsi": "Meşe Odun", "cap": "15 üstü", "miktar": 10, "birim": "Ton", "birim_fiyat": 1500}
            ],
        }
    )
    b = StokBildirim.query.filter_by(fis_id=fis_id).first()
    StokService.approve_notification(b.id)

    mevcut = MevcutStok.query.filter_by(cari_kodu="C-001", kalem="Meşe Odun", birim="Ton").first()
    assert mevcut.miktar == Decimal("0.0000")
    assert b.uygulanan_miktar == Decimal("0.0000")

    FisService.delete_fis(fis_id)
    assert mevcut.miktar == Decimal("0.0000")


def test_duplicate_line_items_detected_by_counter(app):
    _seed_cari_fabrika()
    fis_id = FisService.create_fis(
        {
            "sevk_eden_cari": "Test Kooperatif",
            "cari_kodu": "C-001",
            "sevk_yeri_fabrika": "Test Fabrika",
            "fabrika_kodu": "F-001",
            "sevk_yeri_fis_no": "F-102",
            "plaka_no": "78 AB 102",
            "kalemler": [
                {"agac_cinsi": "Kayın Odun", "cap": "6-15cm arası", "miktar": 10, "birim": "Ton", "birim_fiyat": 1000},
                {"agac_cinsi": "Çam Odun", "cap": "6-15cm arası", "miktar": 5, "birim": "Ton", "birim_fiyat": 1000},
            ],
        }
    )

    fis = db.session.get(Fis, fis_id)
    yeni = [
        {"agac_cinsi": "Kayın Odun", "birim": "Ton", "miktar": 10, "stok_disi": False},
        {"agac_cinsi": "Kayın Odun", "birim": "Ton", "miktar": 10, "stok_disi": False},
    ]
    assert FisService.stok_degisikligi_var_mi(fis, yeni, "C-001") is True


def test_duplicate_mevcut_stok_update_raises_validation_error(app):
    _seed_cari_fabrika()
    s1 = MevcutStok(cari_kodu="C-001", kalem="Çam Odun", birim="Ton", miktar=Decimal("50.0000"))
    s2 = MevcutStok(cari_kodu="C-001", kalem="Kayın Odun", birim="Ton", miktar=Decimal("20.0000"))
    db.session.add_all([s1, s2])
    db.session.commit()

    with pytest.raises(ValidationError):
        StokService.update_stock(
            "mevcut", s2.id, {"cari_kodu": "C-001", "kalem": "Çam Odun", "birim": "Ton", "miktar": "20"}
        )


def test_negative_nan_inf_and_turkish_comma_validation(app):
    _seed_cari_fabrika()

    for bad in ["-5", "0", "nan", "inf", "abc", ""]:
        with pytest.raises(ValidationError):
            StokService.add_manual_stock(
                {"cari_kodu": "C-001", "kalem": "Kayın Odun", "birim": "Ton", "miktar": bad}
            )

    # Türkçe virgüllü sayı kabul edilmeli
    StokService.add_manual_stock(
        {"cari_kodu": "C-001", "kalem": "Kayın Odun", "birim": "Ton", "miktar": "12,5"}
    )
    mevcut = MevcutStok.query.filter_by(cari_kodu="C-001", kalem="Kayın Odun", birim="Ton").first()
    assert mevcut.miktar == Decimal("12.5000")

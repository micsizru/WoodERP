from decimal import Decimal
import pytest
from app.exceptions import ValidationError
from app.extensions import db
from app.models import AuditLog, Fis, MevcutStok, Partner, StockLedgerEntry, StokBildirim
from app.services.fis_service import FisService
from app.services.stok_service import StokService


def _seed():
    db.session.add(Partner(firma_kodu="C-001", partner_type="cari", firma_adi="Kooperatif A", aktif_mi=True))
    db.session.add(Partner(firma_kodu="F-001", partner_type="fabrika", firma_adi="Fabrika A", aktif_mi=True))
    db.session.add(MevcutStok(cari_kodu="C-001", kalem="Kayın Odun", birim="Ton", miktar=Decimal("100.0000")))
    db.session.commit()


def _sample_payload(miktar=25):
    return {
        "sevk_eden_cari": "Kooperatif A",
        "cari_kodu": "C-001",
        "sevk_yeri_fabrika": "Fabrika A",
        "fabrika_kodu": "F-001",
        "sevk_yeri_fis_no": "F-2026-1",
        "plaka_no": "78 YN 001",
        "notes": "Test notu",
        "kalemler": [
            {"agac_cinsi": "Kayın Odun", "cap": "15 üstü", "miktar": miktar, "birim": "Ton", "birim_fiyat": 2000}
        ],
    }


def test_update_fis_rejects_empty_kalemler(app):
    _seed()
    fis_id = FisService.create_fis(_sample_payload())
    payload = _sample_payload()
    payload["kalemler"] = []
    with pytest.raises(ValidationError):
        FisService.update_fis(fis_id, payload)


def test_archive_restore_and_permanent_delete_fis(app):
    _seed()
    fis_id = FisService.create_fis(_sample_payload(25))
    fis = db.session.get(Fis, fis_id)
    assert fis.doc_no.startswith("SVK-")
    assert fis.toplam_tutar == Decimal("50000.00")
    assert fis.created_by == "admin"

    b = StokBildirim.query.filter_by(fis_id=fis_id).first()
    StokService.approve_notification(b.id)

    mevcut = MevcutStok.query.filter_by(cari_kodu="C-001", kalem="Kayın Odun", birim="Ton").first()
    assert mevcut.miktar == Decimal("75.0000")

    # Arşivle: stok ve bildirim korunur
    FisService.archive_fis(fis_id)
    assert fis.aktif_mi is False
    assert mevcut.miktar == Decimal("75.0000")

    # Geri yükle
    FisService.restore_fis(fis_id)
    assert fis.aktif_mi is True

    # Kalıcı sil: onaylı düşüm iade edilir (75 + 25 = 100) ve hareket defterine yazılır
    doc_no = fis.doc_no
    FisService.delete_fis(fis_id)
    assert db.session.get(Fis, fis_id) is None
    assert mevcut.miktar == Decimal("100.0000")

    ledger_types = [m.movement_type for m in StockLedgerEntry.query.order_by(StockLedgerEntry.id.asc()).all()]
    assert ledger_types == ["dispatch_out", "reversal_in"]

    actions = [a.action for a in AuditLog.query.filter_by(entity_id=doc_no).all()]
    assert set(["create", "archive", "restore", "delete"]).issubset(actions)


def test_get_fis_sil_returns_405_and_missing_edit_returns_404(client):
    res_get = client.get("/fis_sil/1")
    assert res_get.status_code == 405

    res_missing = client.post("/fis_duzenle/99999", json=_sample_payload())
    assert res_missing.status_code == 404
    assert res_missing.get_json()["durum"] == "hata"

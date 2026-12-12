from collections import Counter
from datetime import datetime
import math
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Cari, Fabrika, Fis, FisDetayi, MevcutStok, StokBildirim
from app.utils import istanbul_today


def _parse_float(value, field_label: str, allow_zero: bool = False) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(t("validation.required", field=field_label))
    try:
        raw = str(value).strip().replace(",", ".")
        num = float(raw)
    except (TypeError, ValueError):
        raise ValidationError(t("validation.must_be_valid_number", field=field_label))
    if not math.isfinite(num):
        raise ValidationError(t("validation.must_be_finite_number", field=field_label))
    if allow_zero and num < 0:
        raise ValidationError(t("validation.must_not_be_negative", field=field_label))
    if not allow_zero and num <= 0:
        raise ValidationError(t("validation.must_be_positive", field=field_label))
    return num


def _require_non_empty_str(value, field_label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(t("validation.required", field=field_label))
    return value.strip()


class FisService:
    """Fiş yönetim süreçlerini (oluşturma, güncelleme, arşivleme, silme) ve stok hareketlerini yönetir."""

    @staticmethod
    def _validate_and_parse_fis_payload(veri) -> dict:
        if not isinstance(veri, dict):
            raise ValidationError(t("validation.invalid_json_body"))

        tarih_str = veri.get("tarih")
        if tarih_str is None or (isinstance(tarih_str, str) and not tarih_str.strip()):
            tarih = istanbul_today()
        else:
            try:
                tarih = datetime.strptime(str(tarih_str).strip(), "%Y-%m-%d").date()
            except ValueError:
                raise ValidationError(t("validation.invalid_date_format"))

        sevk_eden_cari = _require_non_empty_str(
            veri.get("sevk_eden_cari"), t("validation.field_cari")
        )
        sevk_yeri_fabrika = _require_non_empty_str(
            veri.get("sevk_yeri_fabrika"), t("validation.field_fabrika")
        )
        sevk_yeri_fis_no = _require_non_empty_str(
            veri.get("sevk_yeri_fis_no"), t("validation.field_shipping_fis_no")
        )
        plaka_no = _require_non_empty_str(veri.get("plaka_no"), t("validation.field_plate_no"))

        cari_kodu = (veri.get("cari_kodu") or "").strip() or None
        if cari_kodu and not db.session.get(Cari, cari_kodu):
            raise ValidationError(t("validation.cari_not_found"))

        fabrika_kodu = (veri.get("fabrika_kodu") or "").strip() or None
        if fabrika_kodu and not db.session.get(Fabrika, fabrika_kodu):
            raise ValidationError(t("validation.fabrika_not_found"))

        kalemler_raw = veri.get("kalemler")
        if not isinstance(kalemler_raw, list) or not kalemler_raw:
            raise ValidationError(t("validation.at_least_one_item"))

        parsed_kalemler = []
        for idx, k in enumerate(kalemler_raw, start=1):
            if not isinstance(k, dict):
                raise ValidationError(t("validation.invalid_item_row", idx=idx))
            agac_cinsi = _require_non_empty_str(
                k.get("agac_cinsi"), t("validation.row_wood_type", idx=idx)
            )
            birim = _require_non_empty_str(k.get("birim"), t("validation.row_unit", idx=idx))
            cap_val = k.get("cap")
            cap = str(cap_val).strip() if cap_val and str(cap_val).strip() else "-"
            miktar = _parse_float(
                k.get("miktar"), t("validation.row_quantity", idx=idx), allow_zero=False
            )
            birim_fiyat = _parse_float(
                k.get("birim_fiyat"), t("validation.row_unit_price", idx=idx), allow_zero=True
            )
            stok_disi = bool(k.get("stok_disi_birak", False))

            parsed_kalemler.append(
                {
                    "agac_cinsi": agac_cinsi,
                    "cap": cap,
                    "miktar": miktar,
                    "birim": birim,
                    "birim_fiyat": birim_fiyat,
                    "toplam_tutar": round(miktar * birim_fiyat, 2),
                    "stok_disi": stok_disi,
                }
            )

        return {
            "tarih": tarih,
            "sevk_eden_cari": sevk_eden_cari,
            "cari_kodu": cari_kodu,
            "sevk_yeri_fabrika": sevk_yeri_fabrika,
            "fabrika_kodu": fabrika_kodu,
            "sevk_yeri_fis_no": sevk_yeri_fis_no,
            "plaka_no": plaka_no,
            "kalemler": parsed_kalemler,
        }

    @staticmethod
    def _add_fis_items(fis_id: int, kalemler: list, cari_kodu: str | None, create_notifications: bool):
        for k in kalemler:
            db.session.add(
                FisDetayi(
                    fis_id=fis_id,
                    agac_cinsi=k["agac_cinsi"],
                    cap=k["cap"],
                    miktar=k["miktar"],
                    birim=k["birim"],
                    birim_fiyat=k["birim_fiyat"],
                    toplam_tutar=k["toplam_tutar"],
                    stok_disi=k["stok_disi"],
                )
            )
            if not k["stok_disi"] and create_notifications and cari_kodu:
                db.session.add(
                    StokBildirim(
                        tip="dusum",
                        cari_kodu=cari_kodu,
                        kalem=k["agac_cinsi"],
                        islem_miktari=k["miktar"],
                        birim=k["birim"],
                        durum="bekliyor",
                        fis_id=fis_id,
                    )
                )

    @staticmethod
    def create_fis(veri) -> int:
        parsed = FisService._validate_and_parse_fis_payload(veri)

        yeni_fis = Fis(
            tarih=parsed["tarih"],
            sevk_eden_cari=parsed["sevk_eden_cari"],
            cari_kodu=parsed["cari_kodu"],
            sevk_yeri_fabrika=parsed["sevk_yeri_fabrika"],
            fabrika_kodu=parsed["fabrika_kodu"],
            sevk_yeri_fis_no=parsed["sevk_yeri_fis_no"],
            plaka_no=parsed["plaka_no"],
            aktif_mi=True,
        )
        db.session.add(yeni_fis)
        db.session.flush()

        FisService._add_fis_items(
            yeni_fis.id,
            parsed["kalemler"],
            parsed["cari_kodu"],
            create_notifications=True,
        )
        db.session.commit()
        return yeni_fis.id

    @staticmethod
    def stok_degisikligi_var_mi(fis: Fis, yeni_kalemler: list, yeni_cari_kodu: str | None) -> bool:
        if fis.cari_kodu != yeni_cari_kodu:
            return True

        eski_sayac = Counter(
            (d.agac_cinsi, d.birim, round(float(d.miktar), 4))
            for d in fis.detaylar
            if not d.stok_disi
        )
        yeni_sayac = Counter(
            (k["agac_cinsi"], k["birim"], round(float(k["miktar"]), 4))
            for k in yeni_kalemler
            if not k.get("stok_disi", k.get("stok_disi_birak", False))
        )
        return eski_sayac != yeni_sayac

    @staticmethod
    def stoklari_geri_al(fis_id: int, cari_kodu: str | None):
        eski_bildirimler = StokBildirim.query.filter_by(fis_id=fis_id).all()
        if not eski_bildirimler:
            return

        mevcut_stoklar = {}
        if cari_kodu:
            mevcut_stoklar = {
                (s.kalem, s.birim): s
                for s in MevcutStok.query.filter_by(cari_kodu=cari_kodu).all()
            }

        for b in eski_bildirimler:
            if b.durum == "onaylandi":
                mevcut = mevcut_stoklar.get((b.kalem, b.birim))
                # Hayalet stok sismesini onlemek icin yalnizca fiilen uygulanan miktari iade et.
                iade_miktari = (
                    b.uygulanan_miktar if b.uygulanan_miktar is not None else b.islem_miktari
                )
                if mevcut:
                    if b.tip == "dusum":
                        mevcut.miktar = round(mevcut.miktar + iade_miktari, 4)
                    elif b.tip == "ekleme":
                        mevcut.miktar = round(max(0.0, mevcut.miktar - iade_miktari), 4)
                elif b.tip == "dusum" and iade_miktari > 0 and cari_kodu:
                    db.session.add(
                        MevcutStok(
                            cari_kodu=cari_kodu,
                            kalem=b.kalem,
                            miktar=round(iade_miktari, 4),
                            birim=b.birim,
                        )
                    )
            db.session.delete(b)

    @staticmethod
    def update_fis(fis_id: int, veri):
        fis = db.session.get(Fis, fis_id)
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))

        parsed = FisService._validate_and_parse_fis_payload(veri)
        eski_cari_kodu = fis.cari_kodu
        stok_degisti = FisService.stok_degisikligi_var_mi(
            fis, parsed["kalemler"], parsed["cari_kodu"]
        )

        if stok_degisti:
            FisService.stoklari_geri_al(fis.id, eski_cari_kodu)

        FisDetayi.query.filter_by(fis_id=fis.id).delete(synchronize_session=False)

        fis.tarih = parsed["tarih"]
        fis.sevk_eden_cari = parsed["sevk_eden_cari"]
        fis.cari_kodu = parsed["cari_kodu"]
        fis.sevk_yeri_fabrika = parsed["sevk_yeri_fabrika"]
        fis.fabrika_kodu = parsed["fabrika_kodu"]
        fis.sevk_yeri_fis_no = parsed["sevk_yeri_fis_no"]
        fis.plaka_no = parsed["plaka_no"]

        FisService._add_fis_items(
            fis.id,
            parsed["kalemler"],
            parsed["cari_kodu"],
            create_notifications=stok_degisti,
        )
        db.session.commit()

    @staticmethod
    def archive_fis(fis_id: int):
        """Fişi listeden gizler (soft delete); stok ve bildirim geçmişi korunur."""
        fis = db.session.get(Fis, fis_id)
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))
        fis.aktif_mi = False
        db.session.commit()

    @staticmethod
    def restore_fis(fis_id: int):
        """Arşivlenmiş fişi tekrar aktif listeye alır."""
        fis = db.session.get(Fis, fis_id)
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))
        fis.aktif_mi = True
        db.session.commit()

    @staticmethod
    def delete_fis(fis_id: int):
        """Fişi kalıcı olarak siler ve onaylanmış stok düşümlerini geri alır."""
        fis = db.session.get(Fis, fis_id)
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))
        FisService.stoklari_geri_al(fis.id, fis.cari_kodu)
        db.session.delete(fis)
        db.session.commit()

from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from sqlalchemy.orm import joinedload
from app.exceptions import DuplicateReceiptError, EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Fis, FisDetayi, MevcutStok, Partner, Product, StokBildirim
from app.services.audit_service import AuditService
from app.services.sequence_service import SequenceService
from app.services.stok_service import StokService
from app.utils import istanbul_today, round_money, round_qty


def _parse_decimal(value, field_label: str, allow_zero: bool = False, money: bool = False) -> Decimal:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(t("validation.required", field=field_label))
    try:
        raw = str(value).strip().replace(",", ".")
        num = Decimal(raw)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(t("validation.must_be_valid_number", field=field_label))
    if not num.is_finite():
        raise ValidationError(t("validation.must_be_finite_number", field=field_label))
    if allow_zero and num < 0:
        raise ValidationError(t("validation.must_not_be_negative", field=field_label))
    if not allow_zero and num <= 0:
        raise ValidationError(t("validation.must_be_positive", field=field_label))
    return round_money(num) if money else round_qty(num)


def _require_non_empty_str(value, field_label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(t("validation.required", field=field_label))
    return value.strip()


class FisService:
    """Fis yonetim sureclerini (olusturma, guncelleme, arsivleme, silme) ve stok hareketlerini yonetir."""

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
        notes = (veri.get("notes") or "").strip() if isinstance(veri.get("notes"), str) else None
        notes = notes or None

        cari_kodu = (veri.get("cari_kodu") or "").strip() or None
        if cari_kodu and not Partner.query.filter_by(firma_kodu=cari_kodu, partner_type="cari").first():
            raise ValidationError(t("validation.cari_not_found"))

        fabrika_kodu = (veri.get("fabrika_kodu") or "").strip() or None
        if fabrika_kodu and not Partner.query.filter_by(firma_kodu=fabrika_kodu, partner_type="fabrika").first():
            raise ValidationError(t("validation.fabrika_not_found"))

        kalemler_raw = veri.get("kalemler")
        if not isinstance(kalemler_raw, list) or not kalemler_raw:
            raise ValidationError(t("validation.at_least_one_item"))

        product_map = {p.name: p.id for p in Product.query.all()}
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
            miktar = _parse_decimal(
                k.get("miktar"), t("validation.row_quantity", idx=idx), allow_zero=False, money=False
            )
            birim_fiyat = _parse_decimal(
                k.get("birim_fiyat"), t("validation.row_unit_price", idx=idx), allow_zero=True, money=True
            )
            stok_disi = bool(k.get("stok_disi_birak", False))
            toplam_tutar = round_money(miktar * birim_fiyat)

            parsed_kalemler.append(
                {
                    "product_id": product_map.get(agac_cinsi),
                    "agac_cinsi": agac_cinsi,
                    "cap": cap,
                    "miktar": miktar,
                    "birim": birim,
                    "birim_fiyat": birim_fiyat,
                    "toplam_tutar": toplam_tutar,
                    "stok_disi": stok_disi,
                }
            )

        toplam_belge = round_money(sum((k["toplam_tutar"] for k in parsed_kalemler), Decimal("0.00")))

        return {
            "tarih": tarih,
            "sevk_eden_cari": sevk_eden_cari,
            "cari_kodu": cari_kodu,
            "sevk_yeri_fabrika": sevk_yeri_fabrika,
            "fabrika_kodu": fabrika_kodu,
            "sevk_yeri_fis_no": sevk_yeri_fis_no,
            "plaka_no": plaka_no,
            "notes": notes,
            "kalemler": parsed_kalemler,
            "toplam_tutar": toplam_belge,
            "kalem_sayisi": len(parsed_kalemler),
        }

    @staticmethod
    def _build_fis_items(fis: Fis, kalemler: list, cari_kodu: str | None, create_notifications: bool):
        for k in kalemler:
            fis.detaylar.append(
                FisDetayi(
                    product_id=k["product_id"],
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
                        product_id=k["product_id"],
                        kalem=k["agac_cinsi"],
                        islem_miktari=k["miktar"],
                        birim=k["birim"],
                        durum="bekliyor",
                        fis_id=fis.id,
                    )
                )

    @staticmethod
    def find_duplicate_receipt_no(
        sevk_yeri_fis_no: str, fabrika_kodu: str | None = None, exclude_fis_id: int | None = None
    ) -> Fis | None:
        clean_no = (sevk_yeri_fis_no or "").strip()
        if not clean_no:
            return None
        q = Fis.query.filter(
            Fis.aktif_mi.is_(True),
            db.func.lower(Fis.sevk_yeri_fis_no) == clean_no.lower(),
        )
        if fabrika_kodu:
            q = q.filter(Fis.fabrika_kodu == fabrika_kodu)
        if exclude_fis_id:
            q = q.filter(Fis.id != exclude_fis_id)
        return q.order_by(Fis.id.desc()).first()

    @staticmethod
    def _ensure_not_duplicate_receipt(
        sevk_yeri_fis_no: str,
        fabrika_kodu: str | None,
        confirm_duplicate: bool,
        exclude_fis_id: int | None = None,
    ) -> None:
        if confirm_duplicate:
            return
        mevcut = FisService.find_duplicate_receipt_no(
            sevk_yeri_fis_no,
            fabrika_kodu=fabrika_kodu,
            exclude_fis_id=exclude_fis_id,
        )
        if mevcut:
            existing = {
                "doc_no": mevcut.doc_no,
                "fis_id": mevcut.id,
                "tarih": mevcut.tarih.strftime("%d.%m.%Y"),
                "cari": mevcut.guncel_sevk_eden_cari,
                "fabrika": mevcut.guncel_sevk_yeri_fabrika,
                "sevk_yeri_fis_no": mevcut.sevk_yeri_fis_no,
            }
            raise DuplicateReceiptError(
                t(
                    "validation.duplicate_receipt_confirm",
                    doc_no=existing["doc_no"],
                    date=existing["tarih"],
                    cari=existing["cari"],
                ),
                existing=existing,
            )

    @staticmethod
    def create_fis(veri) -> int:
        parsed = FisService._validate_and_parse_fis_payload(veri)
        confirm_dup = bool(veri.get("confirm_duplicate", False)) if isinstance(veri, dict) else False
        FisService._ensure_not_duplicate_receipt(
            parsed["sevk_yeri_fis_no"],
            parsed["fabrika_kodu"],
            confirm_duplicate=confirm_dup,
        )
        doc_no = SequenceService.next_code("FIS")

        yeni_fis = Fis(
            doc_no=doc_no,
            tarih=parsed["tarih"],
            sevk_eden_cari=parsed["sevk_eden_cari"],
            cari_kodu=parsed["cari_kodu"],
            sevk_yeri_fabrika=parsed["sevk_yeri_fabrika"],
            fabrika_kodu=parsed["fabrika_kodu"],
            sevk_yeri_fis_no=parsed["sevk_yeri_fis_no"],
            plaka_no=parsed["plaka_no"],
            notes=parsed["notes"],
            toplam_tutar=parsed["toplam_tutar"],
            kalem_sayisi=parsed["kalem_sayisi"],
            aktif_mi=True,
        )
        db.session.add(yeni_fis)
        db.session.flush()

        FisService._build_fis_items(
            yeni_fis,
            parsed["kalemler"],
            parsed["cari_kodu"],
            create_notifications=True,
        )

        AuditService.log(
            module="fis",
            action="create",
            entity_type="Fis",
            entity_id=yeni_fis.doc_no,
            summary=(
                f"Yeni fiş oluşturuldu: {yeni_fis.doc_no} ({yeni_fis.sevk_eden_cari} → "
                f"{yeni_fis.sevk_yeri_fabrika}, {yeni_fis.toplam_tutar} TL)"
            ),
            changes={
                "fis_id": yeni_fis.id,
                "tarih": yeni_fis.tarih,
                "plaka_no": yeni_fis.plaka_no,
                "sevk_yeri_fis_no": yeni_fis.sevk_yeri_fis_no,
                "kalem_sayisi": yeni_fis.kalem_sayisi,
                "toplam_tutar": yeni_fis.toplam_tutar,
            },
        )
        db.session.commit()
        return yeni_fis.id

    @staticmethod
    def stok_degisikligi_var_mi(fis: Fis, yeni_kalemler: list, yeni_cari_kodu: str | None) -> bool:
        if fis.cari_kodu != yeni_cari_kodu:
            return True

        eski_sayac = Counter(
            (d.agac_cinsi, d.birim, round_qty(d.miktar))
            for d in fis.detaylar
            if not d.stok_disi
        )
        yeni_sayac = Counter(
            (k["agac_cinsi"], k["birim"], round_qty(k["miktar"]))
            for k in yeni_kalemler
            if not k.get("stok_disi", k.get("stok_disi_birak", False))
        )
        return eski_sayac != yeni_sayac

    @staticmethod
    def stoklari_geri_al(fis: Fis, cari_kodu: str | None):
        eski_bildirimler = StokBildirim.query.filter_by(fis_id=fis.id).all()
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
                iade_miktari = round_qty(
                    b.uygulanan_miktar if b.uygulanan_miktar is not None else b.islem_miktari
                )
                if mevcut:
                    before = round_qty(mevcut.miktar)
                    if b.tip == "dusum":
                        after = round_qty(before + iade_miktari)
                        mevcut.miktar = after
                        if iade_miktari > 0:
                            StokService.record_ledger(
                                movement_type="reversal_in",
                                cari_kodu=cari_kodu,
                                product_id=b.product_id,
                                kalem=b.kalem,
                                birim=b.birim,
                                qty_before=before,
                                qty_change=iade_miktari,
                                qty_after=after,
                                reference_type="fis",
                                reference_id=fis.id,
                                reference_doc_no=fis.doc_no,
                                note=f"Fiş düzenleme/silme iadesi ({fis.doc_no})",
                            )
                    elif b.tip == "ekleme":
                        after = round_qty(max(Decimal("0"), before - iade_miktari))
                        delta = round_qty(after - before)
                        mevcut.miktar = after
                        if delta != 0:
                            StokService.record_ledger(
                                movement_type="reversal_out",
                                cari_kodu=cari_kodu,
                                product_id=b.product_id,
                                kalem=b.kalem,
                                birim=b.birim,
                                qty_before=before,
                                qty_change=delta,
                                qty_after=after,
                                reference_type="fis",
                                reference_id=fis.id,
                                reference_doc_no=fis.doc_no,
                                note=f"Fiş düzenleme/silme geri alımı ({fis.doc_no})",
                            )
                elif b.tip == "dusum" and iade_miktari > 0 and cari_kodu:
                    yeni_stok = MevcutStok(
                        cari_kodu=cari_kodu,
                        product_id=b.product_id,
                        kalem=b.kalem,
                        miktar=iade_miktari,
                        birim=b.birim,
                    )
                    db.session.add(yeni_stok)
                    mevcut_stoklar[(b.kalem, b.birim)] = yeni_stok
                    StokService.record_ledger(
                        movement_type="reversal_in",
                        cari_kodu=cari_kodu,
                        product_id=b.product_id,
                        kalem=b.kalem,
                        birim=b.birim,
                        qty_before=Decimal("0.0000"),
                        qty_change=iade_miktari,
                        qty_after=iade_miktari,
                        reference_type="fis",
                        reference_id=fis.id,
                        reference_doc_no=fis.doc_no,
                        note=f"Fiş düzenleme/silme iadesi ({fis.doc_no})",
                    )
            db.session.delete(b)

    @staticmethod
    def update_fis(fis_id: int, veri):
        fis = Fis.query.options(joinedload(Fis.detaylar)).filter_by(id=fis_id).first()
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))

        parsed = FisService._validate_and_parse_fis_payload(veri)
        confirm_dup = bool(veri.get("confirm_duplicate", False)) if isinstance(veri, dict) else False
        FisService._ensure_not_duplicate_receipt(
            parsed["sevk_yeri_fis_no"],
            parsed["fabrika_kodu"],
            confirm_duplicate=confirm_dup,
            exclude_fis_id=fis_id,
        )
        eski_cari_kodu = fis.cari_kodu
        eski_ozet = {
            "tarih": fis.tarih,
            "cari_kodu": fis.cari_kodu,
            "fabrika_kodu": fis.fabrika_kodu,
            "plaka_no": fis.plaka_no,
            "sevk_yeri_fis_no": fis.sevk_yeri_fis_no,
            "toplam_tutar": fis.toplam_tutar,
            "kalem_sayisi": fis.kalem_sayisi,
        }
        stok_degisti = FisService.stok_degisikligi_var_mi(
            fis, parsed["kalemler"], parsed["cari_kodu"]
        )

        if stok_degisti:
            FisService.stoklari_geri_al(fis, eski_cari_kodu)

        # ORM delete-orphan kullanarak kimlik haritasi uyarisini (SAWarning) onle.
        fis.detaylar.clear()
        db.session.flush()

        fis.tarih = parsed["tarih"]
        fis.sevk_eden_cari = parsed["sevk_eden_cari"]
        fis.cari_kodu = parsed["cari_kodu"]
        fis.sevk_yeri_fabrika = parsed["sevk_yeri_fabrika"]
        fis.fabrika_kodu = parsed["fabrika_kodu"]
        fis.sevk_yeri_fis_no = parsed["sevk_yeri_fis_no"]
        fis.plaka_no = parsed["plaka_no"]
        fis.notes = parsed["notes"]
        fis.toplam_tutar = parsed["toplam_tutar"]
        fis.kalem_sayisi = parsed["kalem_sayisi"]

        FisService._build_fis_items(
            fis,
            parsed["kalemler"],
            parsed["cari_kodu"],
            create_notifications=stok_degisti,
        )

        yeni_ozet = {
            "tarih": fis.tarih,
            "cari_kodu": fis.cari_kodu,
            "fabrika_kodu": fis.fabrika_kodu,
            "plaka_no": fis.plaka_no,
            "sevk_yeri_fis_no": fis.sevk_yeri_fis_no,
            "toplam_tutar": fis.toplam_tutar,
            "kalem_sayisi": fis.kalem_sayisi,
        }
        diff = {k: {"old": eski_ozet[k], "new": yeni_ozet[k]} for k in eski_ozet if eski_ozet[k] != yeni_ozet[k]}
        if stok_degisti:
            diff["stok_bildirimleri"] = {"old": "onceki", "new": "yeniden_olusturuldu"}

        AuditService.log(
            module="fis",
            action="update",
            entity_type="Fis",
            entity_id=fis.doc_no,
            summary=f"Fiş güncellendi: {fis.doc_no} ({fis.toplam_tutar} ₺)",
            changes=diff or None,
        )
        db.session.commit()

    @staticmethod
    def archive_fis(fis_id: int):
        """Fisi listeden gizler (soft delete); stok ve bildirim gecmisi korunur."""
        fis = db.session.get(Fis, fis_id)
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))
        fis.aktif_mi = False
        AuditService.log(
            module="fis",
            action="archive",
            entity_type="Fis",
            entity_id=fis.doc_no,
            summary=f"Fiş arşivlendi: {fis.doc_no}",
        )
        db.session.commit()

    @staticmethod
    def restore_fis(fis_id: int):
        """Arsivlenmis fisi tekrar aktif listeye alir."""
        fis = db.session.get(Fis, fis_id)
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))
        fis.aktif_mi = True
        AuditService.log(
            module="fis",
            action="restore",
            entity_type="Fis",
            entity_id=fis.doc_no,
            summary=f"Fiş arşivden geri yüklendi: {fis.doc_no}",
        )
        db.session.commit()

    @staticmethod
    def delete_fis(fis_id: int):
        """Fisi kalici olarak siler ve onaylanmis stok dusumlerini geri alir."""
        fis = db.session.get(Fis, fis_id)
        if not fis:
            raise EntityNotFoundError(t("validation.fis_not_found"))
        doc_no = fis.doc_no
        cari_name = fis.guncel_sevk_eden_cari
        tutar = fis.toplam_tutar
        FisService.stoklari_geri_al(fis, fis.cari_kodu)
        AuditService.log(
            module="fis",
            action="delete",
            entity_type="Fis",
            entity_id=doc_no,
            summary=f"Fiş kalıcı silindi (stoklar iade edildi): {doc_no} ({cari_name}, {tutar} ₺)",
        )
        db.session.delete(fis)
        db.session.commit()

    @staticmethod
    def bulk_archive_or_restore(ids: list[int], archive: bool = True) -> int:
        """Secilen fisleri tek islemde toplu arsivler veya arsivden geri yukler."""
        clean_ids = [int(i) for i in (ids or []) if str(i).isdigit()]
        if not clean_ids:
            raise ValidationError(t("validation.select_at_least_one"))

        targets = Fis.query.filter(Fis.id.in_(clean_ids)).all()
        changed = 0
        for fis in targets:
            target_active = not archive
            if fis.aktif_mi != target_active:
                fis.aktif_mi = target_active
                changed += 1

        if changed > 0:
            AuditService.log(
                module="fis",
                action="bulk_archive" if archive else "bulk_restore",
                entity_type="Fis",
                entity_id="BULK",
                summary=(
                    f"{changed} adet fiş toplu arşivlendi"
                    if archive
                    else f"{changed} adet fiş arşivden toplu geri yüklendi"
                ),
                changes={"count": changed},
            )
            db.session.commit()
        return changed

    @staticmethod
    def list_fis_paginated(
        arsiv_modu: bool = False,
        search: str = "",
        cari_kodu: str = "",
        fabrika_kodu: str = "",
        baslangic: str = "",
        bitis: str = "",
        sort: str = "tarih_desc",
        page: int = 1,
        per_page: int = 20,
    ):
        q = Fis.query.options(
            joinedload(Fis.cari),
            joinedload(Fis.fabrika),
            joinedload(Fis.bildirimler),
        ).filter(Fis.aktif_mi.is_(not arsiv_modu))

        if cari_kodu:
            q = q.filter(Fis.cari_kodu == cari_kodu)
        if fabrika_kodu:
            q = q.filter(Fis.fabrika_kodu == fabrika_kodu)
        if baslangic:
            try:
                dt_start = datetime.strptime(baslangic, "%Y-%m-%d").date()
                q = q.filter(Fis.tarih >= dt_start)
            except ValueError:
                pass
        if bitis:
            try:
                dt_end = datetime.strptime(bitis, "%Y-%m-%d").date()
                q = q.filter(Fis.tarih <= dt_end)
            except ValueError:
                pass
        if search:
            like = f"%{search.strip()}%"
            q = q.filter(
                db.or_(
                    Fis.doc_no.ilike(like),
                    Fis.sevk_eden_cari.ilike(like),
                    Fis.sevk_yeri_fabrika.ilike(like),
                    Fis.sevk_yeri_fis_no.ilike(like),
                    Fis.plaka_no.ilike(like),
                    Fis.cari_kodu.ilike(like),
                    Fis.fabrika_kodu.ilike(like),
                )
            )

        sort_map = {
            "tarih_desc": (Fis.tarih.desc(), Fis.id.desc()),
            "tarih_asc": (Fis.tarih.asc(), Fis.id.asc()),
            "tutar_desc": (Fis.toplam_tutar.desc(), Fis.id.desc()),
            "tutar_asc": (Fis.toplam_tutar.asc(), Fis.id.desc()),
            "cari_asc": (Fis.sevk_eden_cari.asc(), Fis.id.desc()),
            "cari_desc": (Fis.sevk_eden_cari.desc(), Fis.id.desc()),
        }
        q = q.order_by(*sort_map.get(sort, sort_map["tarih_desc"]))
        return q.paginate(page=max(1, page), per_page=max(1, min(per_page, 100)), error_out=False)

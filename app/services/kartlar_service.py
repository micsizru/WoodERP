from datetime import timedelta
from sqlalchemy import case, func
from sqlalchemy.orm import joinedload
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Fis, FisDetayi, MevcutStok, Partner
from app.services.audit_service import AuditService
from app.services.sequence_service import SequenceService
from app.utils import istanbul_today, round_money, round_qty


def _validate_tur(tur: str) -> str:
    if tur not in ("cari", "fabrika"):
        raise ValidationError(t("validation.invalid_kart_type"))
    return tur


class KartlarService:
    @staticmethod
    def list_partners(tur: str, include_archived: bool = False, search: str = "") -> list[Partner]:
        _validate_tur(tur)
        q = Partner.query.filter_by(partner_type=tur)
        if not include_archived:
            q = q.filter(Partner.aktif_mi.is_(True))
        else:
            q = q.filter(Partner.aktif_mi.is_(False))
        if search:
            like = f"%{search.strip()}%"
            q = q.filter(
                db.or_(
                    Partner.firma_kodu.ilike(like),
                    Partner.firma_adi.ilike(like),
                    Partner.vergi_numarasi.ilike(like),
                    Partner.telefon_no.ilike(like),
                    Partner.firma_adres.ilike(like),
                )
            )
        return q.order_by(Partner.firma_kodu.asc()).all()

    @staticmethod
    def get_active_partners(tur: str) -> list[Partner]:
        _validate_tur(tur)
        return (
            Partner.query.filter_by(partner_type=tur, aktif_mi=True)
            .order_by(Partner.firma_adi.asc())
            .all()
        )

    @staticmethod
    def get_all_hacimler(tip: str = "cari") -> dict:
        """Tum aktif Cari/Fabrika kartlarinin islem hacimlerini tek gruplu sorguda hesaplar (N+1 onleme).

        Arsivlenmis fisleri ve gelecek tarihli fisleri bugunun otesine saymaz.
        """
        if tip not in ("cari", "fabrika"):
            raise ValidationError(t("validation.invalid_volume_type"))

        bugun = istanbul_today()
        bu_ay_baslangic = bugun.replace(day=1)
        son_30_gun_baslangic = bugun - timedelta(days=30)

        kod_kolonu = Fis.cari_kodu if tip == "cari" else Fis.fabrika_kodu

        satirlar = (
            db.session.query(
                kod_kolonu.label("kod"),
                func.coalesce(func.sum(FisDetayi.toplam_tutar), 0).label("tum"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                db.and_(Fis.tarih >= bu_ay_baslangic, Fis.tarih <= bugun),
                                FisDetayi.toplam_tutar,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("bu_ay"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                db.and_(Fis.tarih >= son_30_gun_baslangic, Fis.tarih <= bugun),
                                FisDetayi.toplam_tutar,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("son_30"),
                func.count(func.distinct(Fis.id)).label("fis_sayisi"),
            )
            .join(Fis, Fis.id == FisDetayi.fis_id)
            .filter(Fis.aktif_mi.is_(True), kod_kolonu.isnot(None))
            .group_by(kod_kolonu)
            .all()
        )

        return {
            s.kod: {
                "tum": float(round_money(s.tum or 0)),
                "bu_ay": float(round_money(s.bu_ay or 0)),
                "son_30": float(round_money(s.son_30 or 0)),
                "fis_sayisi": int(s.fis_sayisi or 0),
            }
            for s in satirlar
        }

    @staticmethod
    def get_partner_detail(firma_kodu: str) -> dict:
        partner = Partner.query.filter_by(firma_kodu=firma_kodu).first()
        if not partner:
            raise EntityNotFoundError(t("validation.kart_not_found"))

        hacimler = KartlarService.get_all_hacimler(partner.partner_type).get(
            partner.firma_kodu,
            {"tum": 0.0, "bu_ay": 0.0, "son_30": 0.0, "fis_sayisi": 0},
        )
        fk_col = Fis.cari_kodu if partner.partner_type == "cari" else Fis.fabrika_kodu

        birim_satirlar = (
            db.session.query(
                FisDetayi.birim,
                func.coalesce(func.sum(FisDetayi.miktar), 0).label("toplam_miktar"),
            )
            .join(Fis, Fis.id == FisDetayi.fis_id)
            .filter(Fis.aktif_mi.is_(True), fk_col == partner.firma_kodu)
            .group_by(FisDetayi.birim)
            .all()
        )
        birim_ozeti = [
            {"birim": b.birim, "miktar": float(round_qty(b.toplam_miktar or 0))}
            for b in birim_satirlar
        ]

        son_fisler = (
            Fis.query.options(joinedload(Fis.cari), joinedload(Fis.fabrika), joinedload(Fis.bildirimler))
            .filter(fk_col == partner.firma_kodu)
            .order_by(Fis.tarih.desc(), Fis.id.desc())
            .limit(15)
            .all()
        )

        stoklar = []
        if partner.partner_type == "cari":
            stoklar = (
                MevcutStok.query.filter_by(cari_kodu=partner.firma_kodu)
                .order_by(MevcutStok.kalem.asc())
                .all()
            )

        gecmis = AuditService.recent_for_entity("Partner", partner.firma_kodu, limit=20)
        return {
            "partner": partner,
            "hacim": hacimler,
            "birim_ozeti": birim_ozeti,
            "son_fisler": son_fisler,
            "stoklar": stoklar,
            "gecmis": gecmis,
        }

    @staticmethod
    def add_kart(tur: str, data) -> str:
        _validate_tur(tur)

        firma_adi = (data.get("firma_adi") or "").strip()
        if not firma_adi:
            raise ValidationError(t("validation.required", field=t("validation.field_company_name")))

        mevcut = Partner.query.filter_by(
            partner_type=tur, firma_adi=firma_adi, aktif_mi=True
        ).first()
        if mevcut:
            raise ValidationError(t("validation.duplicate_company", name=firma_adi))

        series_key = "CARI" if tur == "cari" else "FABRIKA"
        yeni_kod = SequenceService.next_code(series_key)

        yeni_kart = Partner(
            firma_kodu=yeni_kod,
            partner_type=tur,
            firma_adi=firma_adi,
            vergi_dairesi=(data.get("vergi_dairesi") or "").strip() or None,
            vergi_numarasi=(data.get("vergi_numarasi") or "").strip() or None,
            firma_adres=(data.get("firma_adres") or "").strip() or None,
            e_posta=(data.get("e_posta") or "").strip() or None,
            telefon_no=(data.get("telefon_no") or "").strip() or None,
            notes=(data.get("notes") or "").strip() or None,
            aktif_mi=True,
        )
        db.session.add(yeni_kart)
        db.session.flush()

        AuditService.log(
            module="partner",
            action="create",
            entity_type="Partner",
            entity_id=yeni_kod,
            summary=f"Yeni {'cari' if tur == 'cari' else 'fabrika'} kartı oluşturuldu: {firma_adi} ({yeni_kod})",
            changes={"partner_type": tur, "firma_adi": firma_adi},
        )
        db.session.commit()
        return yeni_kod

    @staticmethod
    def edit_kart(tur: str, firma_kodu: str, data):
        _validate_tur(tur)
        kart = Partner.query.filter_by(partner_type=tur, firma_kodu=firma_kodu).first()
        if not kart:
            raise EntityNotFoundError(t("validation.kart_not_found"))

        yeni_ad = (data.get("firma_adi") or "").strip()
        if not yeni_ad:
            raise ValidationError(t("validation.required", field=t("validation.field_company_name")))

        mevcut = Partner.query.filter(
            Partner.partner_type == tur,
            Partner.firma_adi == yeni_ad,
            Partner.firma_kodu != firma_kodu,
            Partner.aktif_mi.is_(True),
        ).first()
        if mevcut:
            raise ValidationError(t("validation.duplicate_company_other", name=yeni_ad))

        fields = [
            ("firma_adi", yeni_ad),
            ("vergi_dairesi", (data.get("vergi_dairesi") or "").strip() or None),
            ("vergi_numarasi", (data.get("vergi_numarasi") or "").strip() or None),
            ("firma_adres", (data.get("firma_adres") or "").strip() or None),
            ("e_posta", (data.get("e_posta") or "").strip() or None),
            ("telefon_no", (data.get("telefon_no") or "").strip() or None),
            ("notes", (data.get("notes") or "").strip() or None),
        ]
        diff = {}
        for attr, new_val in fields:
            old_val = getattr(kart, attr)
            if old_val != new_val:
                diff[attr] = {"old": old_val, "new": new_val}
                setattr(kart, attr, new_val)

        AuditService.log(
            module="partner",
            action="update",
            entity_type="Partner",
            entity_id=firma_kodu,
            summary=f"Kart güncellendi: {kart.firma_adi} ({firma_kodu})",
            changes=diff or None,
        )
        db.session.commit()
        return kart

    @staticmethod
    def delete_kart(tur: str, firma_kodu: str):
        """Soft-delete: ID (`firma_kodu`) ve gecmis iliskiler korunur; asla yeniden verilmez."""
        _validate_tur(tur)
        kart = Partner.query.filter_by(partner_type=tur, firma_kodu=firma_kodu).first()
        if not kart:
            raise EntityNotFoundError(t("validation.kart_not_found"))
        if not kart.aktif_mi:
            return
        kart.aktif_mi = False
        AuditService.log(
            module="partner",
            action="archive",
            entity_type="Partner",
            entity_id=firma_kodu,
            summary=f"Kart arşivlendi: {kart.firma_adi} ({firma_kodu})",
        )
        db.session.commit()

    @staticmethod
    def restore_kart(tur: str, firma_kodu: str):
        _validate_tur(tur)
        kart = Partner.query.filter_by(partner_type=tur, firma_kodu=firma_kodu).first()
        if not kart:
            raise EntityNotFoundError(t("validation.kart_not_found"))
        if kart.aktif_mi:
            return
        mevcut = Partner.query.filter(
            Partner.partner_type == tur,
            Partner.firma_adi == kart.firma_adi,
            Partner.firma_kodu != firma_kodu,
            Partner.aktif_mi.is_(True),
        ).first()
        if mevcut:
            raise ValidationError(t("validation.duplicate_company_other", name=kart.firma_adi))
        kart.aktif_mi = True
        AuditService.log(
            module="partner",
            action="restore",
            entity_type="Partner",
            entity_id=firma_kodu,
            summary=f"Arşivli kart geri yüklendi: {kart.firma_adi} ({firma_kodu})",
        )
        db.session.commit()

    @staticmethod
    def bulk_import_partners(tur: str, rows: list) -> dict:
        """Excel'den gelen cari/fabrika listesini satir bazli dogrulayarak toplu ekler."""
        _validate_tur(tur)
        if not isinstance(rows, list) or not rows:
            raise ValidationError(t("validation.import_empty"))

        existing_names = {
            p.firma_adi.strip().lower()
            for p in Partner.query.filter_by(partner_type=tur, aktif_mi=True).all()
        }
        series_key = "CARI" if tur == "cari" else "FABRIKA"
        created_codes: list[str] = []
        skipped: list[dict] = []
        errors: list[dict] = []

        for idx, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                errors.append({"row": idx, "reason": t("validation.invalid_json_body")})
                continue
            firma_adi = str(row.get("firma_adi") or "").strip()
            if not firma_adi:
                errors.append({"row": idx, "reason": t("validation.required", field=t("validation.field_company_name"))})
                continue
            if firma_adi.lower() in existing_names:
                skipped.append({"row": idx, "name": firma_adi, "reason": t("validation.duplicate_company", name=firma_adi)})
                continue

            code = SequenceService.next_code(series_key)
            partner = Partner(
                firma_kodu=code,
                partner_type=tur,
                firma_adi=firma_adi,
                vergi_dairesi=str(row.get("vergi_dairesi") or "").strip() or None,
                vergi_numarasi=str(row.get("vergi_numarasi") or "").strip() or None,
                firma_adres=str(row.get("firma_adres") or "").strip() or None,
                e_posta=str(row.get("e_posta") or "").strip() or None,
                telefon_no=str(row.get("telefon_no") or "").strip() or None,
                notes=str(row.get("notes") or "").strip() or None,
                aktif_mi=True,
            )
            db.session.add(partner)
            existing_names.add(firma_adi.lower())
            created_codes.append(code)

        if created_codes:
            AuditService.log(
                module="partner",
                action="import",
                entity_type="Partner",
                entity_id=f"{tur.upper()}-IMPORT",
                summary=f"Excel'den {len(created_codes)} adet {'cari' if tur == 'cari' else 'fabrika'} kartı aktarıldı",
                changes={"created": len(created_codes), "skipped": len(skipped), "partner_type": tur},
            )
            db.session.commit()

        return {
            "created": len(created_codes),
            "created_codes": created_codes,
            "skipped": skipped,
            "errors": errors,
        }

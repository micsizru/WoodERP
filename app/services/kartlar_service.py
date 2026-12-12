from datetime import timedelta
from sqlalchemy import case, func
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Cari, Fabrika, Fis, FisDetayi
from app.utils import istanbul_today, yeni_firma_kodu_uret


def _resolve_model(tur: str):
    if tur == "cari":
        return Cari
    if tur == "fabrika":
        return Fabrika
    raise ValidationError(t("validation.invalid_kart_type"))


class KartlarService:
    @staticmethod
    def get_all_hacimler(tip: str = "cari") -> dict:
        """
        Tüm aktif Cari veya Fabrika kartlarının işlem hacimlerini tek bir gruplu sorguda hesaplar (N+1 önleme).
        Arşivlenmiş fişleri ve gelecek tarihli fişleri bugünün ötesine saymaz.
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
                func.coalesce(func.sum(FisDetayi.toplam_tutar), 0.0).label("tum"),
                func.coalesce(
                    func.sum(
                        case(
                            (db.and_(Fis.tarih >= bu_ay_baslangic, Fis.tarih <= bugun), FisDetayi.toplam_tutar),
                            else_=0.0,
                        )
                    ),
                    0.0,
                ).label("bu_ay"),
                func.coalesce(
                    func.sum(
                        case(
                            (db.and_(Fis.tarih >= son_30_gun_baslangic, Fis.tarih <= bugun), FisDetayi.toplam_tutar),
                            else_=0.0,
                        )
                    ),
                    0.0,
                ).label("son_30"),
            )
            .join(Fis, Fis.id == FisDetayi.fis_id)
            .filter(Fis.aktif_mi.is_(True), kod_kolonu.isnot(None))
            .group_by(kod_kolonu)
            .all()
        )

        return {
            s.kod: {
                "tum": round(float(s.tum or 0.0), 2),
                "bu_ay": round(float(s.bu_ay or 0.0), 2),
                "son_30": round(float(s.son_30 or 0.0), 2),
            }
            for s in satirlar
        }

    @staticmethod
    def add_kart(tur: str, data) -> str:
        Model = _resolve_model(tur)

        firma_adi = (data.get("firma_adi") or "").strip()
        if not firma_adi:
            raise ValidationError(t("validation.required", field=t("validation.field_company_name")))

        mevcut = Model.query.filter_by(firma_adi=firma_adi, aktif_mi=True).first()
        if mevcut:
            raise ValidationError(t("validation.duplicate_company", name=firma_adi))

        yeni_kod = yeni_firma_kodu_uret(tur, Cari, Fabrika)

        yeni_kart = Model(
            firma_kodu=yeni_kod,
            firma_adi=firma_adi,
            vergi_dairesi=(data.get("vergi_dairesi") or "").strip(),
            vergi_numarasi=(data.get("vergi_numarasi") or "").strip(),
            firma_adres=(data.get("firma_adres") or "").strip(),
            e_posta=(data.get("e_posta") or "").strip(),
            telefon_no=(data.get("telefon_no") or "").strip(),
            aktif_mi=True,
        )
        db.session.add(yeni_kart)
        db.session.commit()
        return yeni_kod

    @staticmethod
    def edit_kart(tur: str, firma_kodu: str, data):
        Model = _resolve_model(tur)
        kart = db.session.get(Model, firma_kodu)
        if not kart:
            raise EntityNotFoundError(t("validation.kart_not_found"))

        yeni_ad = (data.get("firma_adi") or "").strip()
        if not yeni_ad:
            raise ValidationError(t("validation.required", field=t("validation.field_company_name")))

        mevcut = Model.query.filter(
            Model.firma_adi == yeni_ad,
            Model.firma_kodu != firma_kodu,
            Model.aktif_mi.is_(True),
        ).first()
        if mevcut:
            raise ValidationError(t("validation.duplicate_company_other", name=yeni_ad))

        kart.firma_adi = yeni_ad
        kart.vergi_dairesi = (data.get("vergi_dairesi") or "").strip()
        kart.vergi_numarasi = (data.get("vergi_numarasi") or "").strip()
        kart.firma_adres = (data.get("firma_adres") or "").strip()
        kart.e_posta = (data.get("e_posta") or "").strip()
        kart.telefon_no = (data.get("telefon_no") or "").strip()

        db.session.commit()
        return kart

    @staticmethod
    def delete_kart(tur: str, firma_kodu: str):
        Model = _resolve_model(tur)
        kart = db.session.get(Model, firma_kodu)
        if not kart:
            raise EntityNotFoundError(t("validation.kart_not_found"))
        kart.aktif_mi = False
        db.session.commit()

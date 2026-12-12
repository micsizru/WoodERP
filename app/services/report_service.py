from datetime import date
from sqlalchemy import func
from sqlalchemy.orm import aliased
from app.extensions import db
from app.i18n import t, t_domain
from app.models import Cari, Fabrika, Fis, FisDetayi
from app.utils import get_istanbul_time, istanbul_today, sanitize_excel_cell, tarih_araligi_hesapla


class ReportService:
    """Rapor filtreleme, Excel JSON ve PDF bağlam üretim servisi."""

    @staticmethod
    def apply_company_filters(sorgu, cari_kodu="", cari_adi="", fabrika_kodu="", fabrika_adi=""):
        if cari_kodu:
            cari_obj = db.session.get(Cari, cari_kodu)
            if cari_obj:
                sorgu = sorgu.filter(
                    db.or_(
                        Fis.cari_kodu == cari_kodu,
                        db.and_(Fis.cari_kodu.is_(None), Fis.sevk_eden_cari == cari_obj.firma_adi),
                    )
                )
        elif cari_adi:
            sorgu = sorgu.filter(Fis.sevk_eden_cari.ilike(f"%{cari_adi}%"))

        if fabrika_kodu:
            fabrika_obj = db.session.get(Fabrika, fabrika_kodu)
            if fabrika_obj:
                sorgu = sorgu.filter(
                    db.or_(
                        Fis.fabrika_kodu == fabrika_kodu,
                        db.and_(
                            Fis.fabrika_kodu.is_(None),
                            Fis.sevk_yeri_fabrika == fabrika_obj.firma_adi,
                        ),
                    )
                )
        elif fabrika_adi:
            sorgu = sorgu.filter(Fis.sevk_yeri_fabrika.ilike(f"%{fabrika_adi}%"))

        return sorgu

    @staticmethod
    def _query_rows(
        filtre: str,
        baslangic_str: str = "",
        bitis_str: str = "",
        cari_kodu: str = "",
        cari_adi: str = "",
        fabrika_kodu: str = "",
        fabrika_adi: str = "",
    ):
        baslangic, bitis = tarih_araligi_hesapla(filtre, baslangic_str, bitis_str)

        # RAM Darbogazi Korumasi: Tum zamanlar secildiginde son 5 yili kapsa
        if not baslangic:
            bugun = istanbul_today()
            baslangic = date(bugun.year - 5, 1, 1)
            bitis = bugun

        cari_alias = aliased(Cari)
        fabrika_alias = aliased(Fabrika)

        sorgu = (
            db.session.query(
                Fis.id.label("fis_id"),
                Fis.tarih.label("tarih"),
                func.coalesce(cari_alias.firma_adi, Fis.sevk_eden_cari).label("cari"),
                func.coalesce(fabrika_alias.firma_adi, Fis.sevk_yeri_fabrika).label("fabrika"),
                Fis.sevk_yeri_fis_no.label("sevk_yeri_fis_no"),
                Fis.plaka_no.label("plaka_no"),
                FisDetayi.agac_cinsi.label("agac_cinsi"),
                FisDetayi.cap.label("cap"),
                FisDetayi.miktar.label("miktar"),
                FisDetayi.birim.label("birim"),
                FisDetayi.birim_fiyat.label("birim_fiyat"),
                FisDetayi.toplam_tutar.label("toplam_tutar"),
            )
            .join(FisDetayi, Fis.id == FisDetayi.fis_id)
            .outerjoin(cari_alias, Fis.cari_kodu == cari_alias.firma_kodu)
            .outerjoin(fabrika_alias, Fis.fabrika_kodu == fabrika_alias.firma_kodu)
            .filter(Fis.aktif_mi.is_(True), Fis.tarih >= baslangic, Fis.tarih <= bitis)
        )

        if filtre != "god_mode":
            sorgu = ReportService.apply_company_filters(
                sorgu, cari_kodu, cari_adi, fabrika_kodu, fabrika_adi
            )

        sonuclar = sorgu.order_by(Fis.tarih.desc(), Fis.id.desc()).all()
        return sonuclar, baslangic, bitis

    @staticmethod
    def get_excel_payload(params) -> dict:
        filtre = params.get("filtre", "")
        baslangic_str = params.get("baslangic", "")
        bitis_str = params.get("bitis", "")
        cari_kodu = params.get("cari_kodu", "")
        cari_adi = params.get("cari_adi", "")
        fabrika_kodu = params.get("fabrika_kodu", "")
        fabrika_adi = params.get("fabrika_adi", "")

        sonuclar, baslangic, bitis = ReportService._query_rows(
            filtre, baslangic_str, bitis_str, cari_kodu, cari_adi, fabrika_kodu, fabrika_adi
        )

        json_data = []
        for r in sonuclar:
            json_data.append(
                {
                    "Fiş No": r.fis_id,
                    "Tarih": r.tarih.strftime("%d.%m.%Y") if hasattr(r.tarih, "strftime") else r.tarih,
                    "Sevkiyat Fiş No": sanitize_excel_cell(r.sevk_yeri_fis_no),
                    "Sevk Eden Cari": sanitize_excel_cell(r.cari),
                    "Fabrika": sanitize_excel_cell(r.fabrika),
                    "Plaka No": sanitize_excel_cell(r.plaka_no),
                    "Ağaç Cinsi": sanitize_excel_cell(t_domain("wood", r.agac_cinsi)),
                    "Çap": sanitize_excel_cell(t_domain("diameter", r.cap)),
                    "Miktar": r.miktar,
                    "Birim": sanitize_excel_cell(t_domain("unit", r.birim)),
                    "Birim Fiyat": r.birim_fiyat,
                    "Toplam Tutar": r.toplam_tutar,
                }
            )

        return {
            "filename": f"WoodERP_Rapor_{baslangic}_{bitis}.xlsx",
            "data": json_data,
        }

    @staticmethod
    def get_pdf_context(params) -> dict:
        filtre = params.get("filtre", "")
        baslangic_str = params.get("baslangic", "")
        bitis_str = params.get("bitis", "")
        cari_kodu = params.get("cari_kodu", "")
        cari_adi = params.get("cari_adi", "")
        fabrika_kodu = params.get("fabrika_kodu", "")
        fabrika_adi = params.get("fabrika_adi", "")

        sonuclar, baslangic, bitis = ReportService._query_rows(
            filtre, baslangic_str, bitis_str, cari_kodu, cari_adi, fabrika_kodu, fabrika_adi
        )

        cari_isim = t("common.all")
        fabrika_isim = t("common.all")
        if filtre != "god_mode":
            if cari_kodu:
                c = db.session.get(Cari, cari_kodu)
                if c:
                    cari_isim = c.firma_adi
            elif cari_adi:
                cari_isim = cari_adi

            if fabrika_kodu:
                f = db.session.get(Fabrika, fabrika_kodu)
                if f:
                    fabrika_isim = f.firma_adi
            elif fabrika_adi:
                fabrika_isim = fabrika_adi

        islenmis_sonuclar = []
        toplam_genel = 0.0
        for res in sonuclar:
            islenmis_sonuclar.append(
                {
                    "id": res.fis_id,
                    "tarih": res.tarih,
                    "cari": res.cari,
                    "fabrika": res.fabrika,
                    "plaka_no": res.plaka_no,
                    "agac_cinsi": res.agac_cinsi,
                    "cap": res.cap,
                    "miktar": res.miktar,
                    "birim": res.birim,
                    "birim_fiyat": res.birim_fiyat,
                    "toplam_tutar": res.toplam_tutar,
                }
            )
            toplam_genel += res.toplam_tutar

        return {
            "sonuclar": islenmis_sonuclar,
            "baslangic": baslangic,
            "bitis": bitis,
            "cari_isim": cari_isim,
            "fabrika_isim": fabrika_isim,
            "toplam_genel": round(toplam_genel, 2),
            "simdi": get_istanbul_time(),
        }

from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from sqlalchemy import exists, func
from sqlalchemy.orm import aliased
from app.exceptions import ValidationError
from app.extensions import db
from app.i18n import t, t_domain
from app.models import Fis, FisDetayi, Partner, StokBildirim
from app.utils import (
    get_istanbul_time,
    round_money,
    round_qty,
    sanitize_excel_cell,
    tarih_araligi_hesapla,
)

DEFAULT_PER_PAGE = 40
MAX_PER_PAGE = 100
VALID_STOCK_STATUSES = ("bekliyor", "onaylandi", "kismi", "reddedildi", "stok_disi")
_STOCK_STATUS_KEYS = {
    "bekliyor": "fis.status_bekliyor",
    "onaylandi": "fis.status_onaylandi",
    "kismi": "fis.status_kismi",
    "reddedildi": "fis.status_reddedildi",
    "stok_disi": "fis.status_stok_disi",
}
VALID_SORTS = ("date_desc", "date_asc", "total_desc", "total_asc", "qty_desc", "qty_asc")
QUICK_PERIOD_KEYS = (
    "tumu",
    "bugun",
    "son_3_gun",
    "son_hafta",
    "bu_hafta",
    "onceki_hafta",
    "son_ay",
)


def _extract_list(params, key: str) -> list[str]:
    if hasattr(params, "getlist"):
        raw = params.getlist(key)
    else:
        val = params.get(key)
        raw = val if isinstance(val, (list, tuple)) else ([val] if val is not None else [])
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        v = str(item or "").strip()
        if v and v not in seen:
            seen.add(v)
            cleaned.append(v)
    return cleaned


def _parse_optional_amount(raw: str) -> Decimal | None:
    text = (raw or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        val = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValidationError(t("validation.must_be_valid_number", field=t("raporlar.label_amount_range")))
    if not val.is_finite():
        raise ValidationError(t("validation.must_be_finite_number", field=t("raporlar.label_amount_range")))
    if val < 0:
        raise ValidationError(t("validation.must_not_be_negative", field=t("raporlar.label_amount_range")))
    return round_money(val)


def _parse_int(raw, default: int, minimum: int = 1, maximum: int | None = None) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    if val < minimum:
        return minimum
    if maximum is not None and val > maximum:
        return maximum
    return val


def _apply_stock_status_filter(sorgu, status: str):
    has_any = exists().where(StokBildirim.fis_id == Fis.id)
    has_pending = exists().where(StokBildirim.fis_id == Fis.id, StokBildirim.durum == "bekliyor")
    has_approved = exists().where(StokBildirim.fis_id == Fis.id, StokBildirim.durum == "onaylandi")
    has_rejected = exists().where(StokBildirim.fis_id == Fis.id, StokBildirim.durum == "reddedildi")
    has_non_pending = exists().where(StokBildirim.fis_id == Fis.id, StokBildirim.durum != "bekliyor")
    has_non_rejected = exists().where(StokBildirim.fis_id == Fis.id, StokBildirim.durum != "reddedildi")

    if status == "stok_disi":
        return sorgu.filter(~has_any)
    if status == "bekliyor":
        return sorgu.filter(has_pending, ~has_non_pending)
    if status == "reddedildi":
        return sorgu.filter(has_rejected, ~has_non_rejected)
    if status == "kismi":
        return sorgu.filter(has_pending, has_non_pending)
    if status == "onaylandi":
        return sorgu.filter(has_approved, ~has_pending)
    return sorgu


def _period_mode_and_parts(filtre: str) -> dict:
    info = {"mode": "tumu", "yil": "", "ay": "", "hafta": ""}
    if not filtre or filtre in ("tumu", "god_mode"):
        info["mode"] = "tumu"
    elif filtre in QUICK_PERIOD_KEYS:
        info["mode"] = filtre
    elif filtre.startswith("yil_"):
        info["mode"] = "yil"
        parts = filtre.split("_")
        if len(parts) >= 2:
            info["yil"] = parts[1]
    elif filtre.startswith("ay_"):
        info["mode"] = "ay"
        parts = filtre.split("_")
        if len(parts) >= 3:
            info["yil"] = parts[1]
            info["ay"] = str(int(parts[2])) if parts[2].isdigit() else parts[2]
    elif filtre.startswith("hafta_"):
        info["mode"] = "hafta"
        parts = filtre.split("_")
        if len(parts) >= 4:
            info["yil"] = parts[1]
            info["ay"] = str(int(parts[2])) if parts[2].isdigit() else parts[2]
            info["hafta"] = parts[3]
    elif filtre == "ozel":
        info["mode"] = "ozel"
    return info


class ReportService:
    """Rapor filtreleme, canli onizleme, SQL ozet, Excel JSON ve PDF baglam servisi."""

    @staticmethod
    def build_filter_spec(params) -> dict:
        raw_filtre = (params.get("filtre") or "tumu").strip()
        baslangic_str = (params.get("baslangic") or "").strip()
        bitis_str = (params.get("bitis") or "").strip()

        baslangic, bitis = tarih_araligi_hesapla(raw_filtre, baslangic_str, bitis_str)
        is_god_mode = raw_filtre == "god_mode"
        effective_filtre = "tumu" if is_god_mode else raw_filtre

        cari_kodlari = [] if is_god_mode else _extract_list(params, "cari_kodu")
        fabrika_kodlari = [] if is_god_mode else _extract_list(params, "fabrika_kodu")
        cari_adi = "" if is_god_mode else (params.get("cari_adi") or "").strip()
        fabrika_adi = "" if is_god_mode else (params.get("fabrika_adi") or "").strip()
        agac_cinsleri = [] if is_god_mode else _extract_list(params, "agac_cinsi")
        caplar = [] if is_god_mode else _extract_list(params, "cap")
        birimler = [] if is_god_mode else _extract_list(params, "birim")
        stok_durumu = "" if is_god_mode else (params.get("stok_durumu") or "").strip()
        if stok_durumu not in VALID_STOCK_STATUSES:
            stok_durumu = ""
        plaka = "" if is_god_mode else (params.get("plaka") or "").strip()
        q = "" if is_god_mode else (params.get("q") or "").strip()

        min_tutar = None if is_god_mode else _parse_optional_amount(params.get("min_tutar") or "")
        max_tutar = None if is_god_mode else _parse_optional_amount(params.get("max_tutar") or "")
        if min_tutar is not None and max_tutar is not None and min_tutar > max_tutar:
            raise ValidationError(t("validation.min_gt_max_amount"))

        sort = (params.get("sort") or "date_desc").strip()
        if sort not in VALID_SORTS:
            sort = "date_desc"

        page = _parse_int(params.get("page"), default=1, minimum=1)
        per_page = _parse_int(params.get("per_page"), default=DEFAULT_PER_PAGE, minimum=10, maximum=MAX_PER_PAGE)

        return {
            "filtre": effective_filtre,
            "is_god_mode": is_god_mode,
            "baslangic": baslangic,
            "bitis": bitis,
            "baslangic_str": baslangic_str,
            "bitis_str": bitis_str,
            "period_ui": _period_mode_and_parts(effective_filtre),
            "cari_kodlari": cari_kodlari,
            "cari_adi": cari_adi,
            "fabrika_kodlari": fabrika_kodlari,
            "fabrika_adi": fabrika_adi,
            "agac_cinsleri": agac_cinsleri,
            "caplar": caplar,
            "birimler": birimler,
            "stok_durumu": stok_durumu,
            "min_tutar": min_tutar,
            "max_tutar": max_tutar,
            "plaka": plaka,
            "q": q,
            "sort": sort,
            "page": page,
            "per_page": per_page,
        }

    @staticmethod
    def apply_company_filters(sorgu, cari_kodlari=None, cari_adi="", fabrika_kodlari=None, fabrika_adi=""):
        if isinstance(cari_kodlari, str):
            cari_kodlari = [cari_kodlari] if cari_kodlari else []
        if isinstance(fabrika_kodlari, str):
            fabrika_kodlari = [fabrika_kodlari] if fabrika_kodlari else []

        if cari_kodlari:
            partners = Partner.query.filter(
                Partner.firma_kodu.in_(cari_kodlari), Partner.partner_type == "cari"
            ).all()
            names = [p.firma_adi for p in partners]
            clauses = [Fis.cari_kodu.in_(cari_kodlari)]
            if names:
                clauses.append(db.and_(Fis.cari_kodu.is_(None), Fis.sevk_eden_cari.in_(names)))
            sorgu = sorgu.filter(db.or_(*clauses))
        elif cari_adi:
            sorgu = sorgu.filter(Fis.sevk_eden_cari.ilike(f"%{cari_adi}%"))

        if fabrika_kodlari:
            partners = Partner.query.filter(
                Partner.firma_kodu.in_(fabrika_kodlari), Partner.partner_type == "fabrika"
            ).all()
            names = [p.firma_adi for p in partners]
            clauses = [Fis.fabrika_kodu.in_(fabrika_kodlari)]
            if names:
                clauses.append(db.and_(Fis.fabrika_kodu.is_(None), Fis.sevk_yeri_fabrika.in_(names)))
            sorgu = sorgu.filter(db.or_(*clauses))
        elif fabrika_adi:
            sorgu = sorgu.filter(Fis.sevk_yeri_fabrika.ilike(f"%{fabrika_adi}%"))

        return sorgu

    @staticmethod
    def _build_filtered_base(spec: dict):
        """Tum rapor ciktilari (onizleme, SQL ozet, Excel, PDF) icin ortak filtreli sorgu temeli."""
        cari_alias = aliased(Partner)
        fabrika_alias = aliased(Partner)

        sorgu = (
            db.session.query(Fis, FisDetayi, cari_alias, fabrika_alias)
            .join(FisDetayi, Fis.id == FisDetayi.fis_id)
            .outerjoin(cari_alias, Fis.cari_kodu == cari_alias.firma_kodu)
            .outerjoin(fabrika_alias, Fis.fabrika_kodu == fabrika_alias.firma_kodu)
            .filter(Fis.aktif_mi.is_(True))
        )

        # Yil limiti kaldirildi: baslangic/bitis None ise tum aktif kayitlar sorgulanir.
        if spec["baslangic"] is not None:
            sorgu = sorgu.filter(Fis.tarih >= spec["baslangic"])
        if spec["bitis"] is not None:
            sorgu = sorgu.filter(Fis.tarih <= spec["bitis"])

        sorgu = ReportService.apply_company_filters(
            sorgu,
            cari_kodlari=spec["cari_kodlari"],
            cari_adi=spec["cari_adi"],
            fabrika_kodlari=spec["fabrika_kodlari"],
            fabrika_adi=spec["fabrika_adi"],
        )

        if spec["agac_cinsleri"]:
            sorgu = sorgu.filter(FisDetayi.agac_cinsi.in_(spec["agac_cinsleri"]))
        if spec["caplar"]:
            sorgu = sorgu.filter(FisDetayi.cap.in_(spec["caplar"]))
        if spec["birimler"]:
            sorgu = sorgu.filter(FisDetayi.birim.in_(spec["birimler"]))
        if spec["stok_durumu"]:
            sorgu = _apply_stock_status_filter(sorgu, spec["stok_durumu"])
        if spec["min_tutar"] is not None:
            sorgu = sorgu.filter(FisDetayi.toplam_tutar >= spec["min_tutar"])
        if spec["max_tutar"] is not None:
            sorgu = sorgu.filter(FisDetayi.toplam_tutar <= spec["max_tutar"])
        if spec["plaka"]:
            sorgu = sorgu.filter(Fis.plaka_no.ilike(f"%{spec['plaka']}%"))
        if spec["q"]:
            like = f"%{spec['q']}%"
            sorgu = sorgu.filter(
                db.or_(
                    Fis.doc_no.ilike(like),
                    Fis.sevk_yeri_fis_no.ilike(like),
                    Fis.plaka_no.ilike(like),
                    Fis.sevk_eden_cari.ilike(like),
                    Fis.sevk_yeri_fabrika.ilike(like),
                    cari_alias.firma_adi.ilike(like),
                    fabrika_alias.firma_adi.ilike(like),
                    FisDetayi.agac_cinsi.ilike(like),
                )
            )

        return sorgu, cari_alias, fabrika_alias

    @staticmethod
    def _apply_sort(sorgu, sort: str):
        if sort == "date_asc":
            return sorgu.order_by(Fis.tarih.asc(), Fis.id.asc(), FisDetayi.id.asc())
        if sort == "total_desc":
            return sorgu.order_by(FisDetayi.toplam_tutar.desc(), Fis.tarih.desc(), Fis.id.desc())
        if sort == "total_asc":
            return sorgu.order_by(FisDetayi.toplam_tutar.asc(), Fis.tarih.desc(), Fis.id.desc())
        if sort == "qty_desc":
            return sorgu.order_by(FisDetayi.miktar.desc(), Fis.tarih.desc(), Fis.id.desc())
        if sort == "qty_asc":
            return sorgu.order_by(FisDetayi.miktar.asc(), Fis.tarih.desc(), Fis.id.desc())
        return sorgu.order_by(Fis.tarih.desc(), Fis.id.desc(), FisDetayi.id.asc())

    @staticmethod
    def _row_projection(cari_alias, fabrika_alias):
        return (
            Fis.id.label("fis_id"),
            Fis.doc_no.label("doc_no"),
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

    @staticmethod
    def _query_rows(spec: dict, limit: int | None = None, offset: int = 0):
        base, cari_alias, fabrika_alias = ReportService._build_filtered_base(spec)
        sorgu = base.with_entities(*ReportService._row_projection(cari_alias, fabrika_alias))
        sorgu = ReportService._apply_sort(sorgu, spec["sort"])
        if limit is not None:
            sorgu = sorgu.limit(limit).offset(offset)
        return sorgu.all()

    @staticmethod
    def _compute_aggregates(spec: dict) -> dict:
        base, _, _ = ReportService._build_filtered_base(spec)
        total_rows, total_fis, grand_total = base.with_entities(
            func.count(FisDetayi.id),
            func.count(func.distinct(Fis.id)),
            func.coalesce(func.sum(FisDetayi.toplam_tutar), 0),
        ).one()

        unit_rows = (
            base.with_entities(
                FisDetayi.birim.label("birim"),
                func.coalesce(func.sum(FisDetayi.miktar), 0).label("toplam"),
            )
            .group_by(FisDetayi.birim)
            .order_by(FisDetayi.birim.asc())
            .all()
        )
        unit_totals = [
            {
                "birim": r.birim or "-",
                "label": t_domain("unit", r.birim or "-"),
                "miktar": float(round_qty(r.toplam)),
            }
            for r in unit_rows
        ]
        return {
            "total_rows": int(total_rows or 0),
            "total_fis": int(total_fis or 0),
            "grand_total": float(round_money(grand_total or Decimal("0"))),
            "unit_totals": unit_totals,
        }

    @staticmethod
    def _format_period_label(spec: dict) -> str:
        filtre = spec["filtre"]
        if not filtre or filtre == "tumu":
            return t("raporlar.period_all_time")
        labels = {
            "bugun": t("raporlar.quick_today"),
            "son_3_gun": t("raporlar.quick_last_3_days"),
            "son_hafta": t("raporlar.quick_last_week"),
            "bu_hafta": t("raporlar.quick_this_week"),
            "onceki_hafta": t("raporlar.quick_prev_week"),
            "son_ay": t("raporlar.quick_last_month"),
        }
        if filtre in labels:
            return labels[filtre]
        if spec["baslangic"] and spec["bitis"]:
            return f"{spec['baslangic'].strftime('%d.%m.%Y')} – {spec['bitis'].strftime('%d.%m.%Y')}"
        return filtre

    @staticmethod
    def _serialize_spec_params(spec: dict, include_page: bool = False) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        if spec["filtre"] and spec["filtre"] != "tumu":
            pairs.append(("filtre", spec["filtre"]))
            if spec["filtre"] == "ozel":
                if spec["baslangic_str"]:
                    pairs.append(("baslangic", spec["baslangic_str"]))
                if spec["bitis_str"]:
                    pairs.append(("bitis", spec["bitis_str"]))
        for k in spec["cari_kodlari"]:
            pairs.append(("cari_kodu", k))
        if spec["cari_adi"]:
            pairs.append(("cari_adi", spec["cari_adi"]))
        for k in spec["fabrika_kodlari"]:
            pairs.append(("fabrika_kodu", k))
        if spec["fabrika_adi"]:
            pairs.append(("fabrika_adi", spec["fabrika_adi"]))
        for v in spec["agac_cinsleri"]:
            pairs.append(("agac_cinsi", v))
        for v in spec["caplar"]:
            pairs.append(("cap", v))
        for v in spec["birimler"]:
            pairs.append(("birim", v))
        if spec["stok_durumu"]:
            pairs.append(("stok_durumu", spec["stok_durumu"]))
        if spec["min_tutar"] is not None:
            pairs.append(("min_tutar", str(spec["min_tutar"])))
        if spec["max_tutar"] is not None:
            pairs.append(("max_tutar", str(spec["max_tutar"])))
        if spec["plaka"]:
            pairs.append(("plaka", spec["plaka"]))
        if spec["q"]:
            pairs.append(("q", spec["q"]))
        if spec["sort"] and spec["sort"] != "date_desc":
            pairs.append(("sort", spec["sort"]))
        if include_page and spec["page"] > 1:
            pairs.append(("page", str(spec["page"])))
        return pairs

    @staticmethod
    def _build_chips(spec: dict, partner_name_map: dict[str, str]) -> list[dict]:
        """Aktif filtreleri tek tikla kaldirilabilir chip listesi olarak dondurur."""
        base_pairs = ReportService._serialize_spec_params(spec, include_page=False)

        def remove_url(predicate) -> str:
            kept = [p for p in base_pairs if not predicate(p[0], p[1])]
            qs = urlencode(kept)
            return f"/raporlar?{qs}" if qs else "/raporlar"

        chips: list[dict] = []
        if spec["filtre"] and spec["filtre"] != "tumu":
            chips.append(
                {
                    "label": f"{t('raporlar.filter_period')}: {ReportService._format_period_label(spec)}",
                    "remove_url": remove_url(lambda k, v: k in ("filtre", "baslangic", "bitis")),
                }
            )
        for code in spec["cari_kodlari"]:
            name = partner_name_map.get(code, code)
            chips.append(
                {
                    "label": f"{t('common.cari')}: {name}",
                    "remove_url": remove_url(lambda k, v, c=code: k == "cari_kodu" and v == c),
                }
            )
        if spec["cari_adi"]:
            chips.append(
                {
                    "label": f"{t('common.cari')}: {spec['cari_adi']}",
                    "remove_url": remove_url(lambda k, v: k == "cari_adi"),
                }
            )
        for code in spec["fabrika_kodlari"]:
            name = partner_name_map.get(code, code)
            chips.append(
                {
                    "label": f"{t('common.fabrika')}: {name}",
                    "remove_url": remove_url(lambda k, v, c=code: k == "fabrika_kodu" and v == c),
                }
            )
        if spec["fabrika_adi"]:
            chips.append(
                {
                    "label": f"{t('common.fabrika')}: {spec['fabrika_adi']}",
                    "remove_url": remove_url(lambda k, v: k == "fabrika_adi"),
                }
            )
        for wood in spec["agac_cinsleri"]:
            chips.append(
                {
                    "label": f"{t('raporlar.filter_product')}: {t_domain('wood', wood)}",
                    "remove_url": remove_url(lambda k, v, w=wood: k == "agac_cinsi" and v == w),
                }
            )
        for cap in spec["caplar"]:
            chips.append(
                {
                    "label": f"{t('raporlar.filter_diameter')}: {t_domain('diameter', cap)}",
                    "remove_url": remove_url(lambda k, v, c=cap: k == "cap" and v == c),
                }
            )
        for birim in spec["birimler"]:
            chips.append(
                {
                    "label": f"{t('raporlar.filter_unit')}: {t_domain('unit', birim)}",
                    "remove_url": remove_url(lambda k, v, b=birim: k == "birim" and v == b),
                }
            )
        if spec["stok_durumu"]:
            chips.append(
                {
                    "label": f"{t('raporlar.filter_stock_status')}: {t(_STOCK_STATUS_KEYS[spec['stok_durumu']])}",
                    "remove_url": remove_url(lambda k, v: k == "stok_durumu"),
                }
            )
        if spec["min_tutar"] is not None or spec["max_tutar"] is not None:
            min_s = f"{spec['min_tutar']:.2f}" if spec["min_tutar"] is not None else "0"
            max_s = f"{spec['max_tutar']:.2f}" if spec["max_tutar"] is not None else "∞"
            chips.append(
                {
                    "label": f"{t('raporlar.label_amount_range')}: {min_s} – {max_s} ₺",
                    "remove_url": remove_url(lambda k, v: k in ("min_tutar", "max_tutar")),
                }
            )
        if spec["plaka"]:
            chips.append(
                {
                    "label": f"{t('fis.label_plate')}: {spec['plaka']}",
                    "remove_url": remove_url(lambda k, v: k == "plaka"),
                }
            )
        if spec["q"]:
            chips.append(
                {
                    "label": f"{t('raporlar.search_chip')}: {spec['q']}",
                    "remove_url": remove_url(lambda k, v: k == "q"),
                }
            )
        return chips

    @staticmethod
    def _count_drawer_filters(spec: dict) -> int:
        count = 0
        if spec["filtre"] and spec["filtre"] != "tumu":
            count += 1
        count += len(spec["cari_kodlari"]) + (1 if spec["cari_adi"] else 0)
        count += len(spec["fabrika_kodlari"]) + (1 if spec["fabrika_adi"] else 0)
        count += len(spec["agac_cinsleri"])
        count += len(spec["caplar"])
        count += len(spec["birimler"])
        if spec["stok_durumu"]:
            count += 1
        if spec["min_tutar"] is not None or spec["max_tutar"] is not None:
            count += 1
        if spec["plaka"]:
            count += 1
        return count

    @staticmethod
    def _summarize_units(sonuclar) -> list[dict]:
        totals: dict[str, Decimal] = {}
        for r in sonuclar:
            unit = r.birim or "-"
            totals[unit] = totals.get(unit, Decimal("0")) + round_qty(r.miktar)
        return [
            {
                "birim": u,
                "label": t_domain("unit", u),
                "miktar": float(round_qty(v)),
            }
            for u, v in sorted(totals.items(), key=lambda x: x[0])
        ]

    @staticmethod
    def get_builder_context(params, partner_name_map: dict[str, str] | None = None) -> dict:
        """Rapor olusturucu ekrani icin yalnizca ozet ve chipleri dondurur (gereksiz 40 satir sorgusunu atlar)."""
        spec = ReportService.build_filter_spec(params)
        agg = ReportService._compute_aggregates(spec)
        export_qs = urlencode(ReportService._serialize_spec_params(spec, include_page=False))
        chips = ReportService._build_chips(spec, partner_name_map or {})
        return {
            "spec": spec,
            "agg": agg,
            "chips": chips,
            "active_filter_count": ReportService._count_drawer_filters(spec),
            "period_label": ReportService._format_period_label(spec),
            "export_qs": export_qs,
        }

    @staticmethod
    def get_report_view(params, partner_name_map: dict[str, str] | None = None) -> dict:
        spec = ReportService.build_filter_spec(params)
        agg = ReportService._compute_aggregates(spec)
        total_rows = agg["total_rows"]
        per_page = spec["per_page"]
        total_pages = max(1, (total_rows + per_page - 1) // per_page)
        page = min(spec["page"], total_pages)
        spec["page"] = page

        raw_rows = ReportService._query_rows(spec, limit=per_page, offset=(page - 1) * per_page)
        rows = [
            {
                "fis_id": r.fis_id,
                "doc_no": r.doc_no or f"#{r.fis_id}",
                "tarih": r.tarih,
                "cari": r.cari,
                "fabrika": r.fabrika,
                "sevk_yeri_fis_no": r.sevk_yeri_fis_no,
                "plaka_no": r.plaka_no,
                "agac_cinsi": r.agac_cinsi,
                "cap": r.cap,
                "miktar": float(round_qty(r.miktar)),
                "birim": r.birim,
                "birim_fiyat": float(round_money(r.birim_fiyat)),
                "toplam_tutar": float(round_money(r.toplam_tutar)),
            }
            for r in raw_rows
        ]

        export_qs = urlencode(ReportService._serialize_spec_params(spec, include_page=False))
        base_no_page = ReportService._serialize_spec_params(spec, include_page=False)

        def page_url(p: int) -> str:
            pairs = list(base_no_page)
            if p > 1:
                pairs.append(("page", str(p)))
            qs = urlencode(pairs)
            return f"/raporlar?{qs}" if qs else "/raporlar"

        chips = ReportService._build_chips(spec, partner_name_map or {})
        return {
            "spec": spec,
            "rows": rows,
            "agg": agg,
            "chips": chips,
            "active_filter_count": ReportService._count_drawer_filters(spec),
            "period_label": ReportService._format_period_label(spec),
            "export_qs": export_qs,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "prev_url": page_url(page - 1) if page > 1 else None,
            "next_url": page_url(page + 1) if page < total_pages else None,
            "page_urls": [
                (p, page_url(p))
                for p in range(max(1, page - 2), min(total_pages, page + 2) + 1)
            ],
        }

    @staticmethod
    def get_summary_payload(params, partner_name_map: dict[str, str] | None = None) -> dict:
        """Sagdaki rapor ozet karti icin hafif SQL aggregate ve opsiyonel ilk 5 ornek satir."""
        spec = ReportService.build_filter_spec(params)
        agg = ReportService._compute_aggregates(spec)
        sample_rows = []
        if agg["total_rows"] > 0:
            raw_sample = ReportService._query_rows(spec, limit=5, offset=0)
            for r in raw_sample:
                sample_rows.append(
                    {
                        "doc_no": r.doc_no or f"#{r.fis_id}",
                        "tarih": r.tarih.strftime("%d.%m.%Y") if hasattr(r.tarih, "strftime") else str(r.tarih),
                        "cari": r.cari,
                        "fabrika": r.fabrika,
                        "agac_cinsi": t_domain("wood", r.agac_cinsi),
                        "miktar": float(round_qty(r.miktar)),
                        "birim": t_domain("unit", r.birim),
                        "toplam_tutar": float(round_money(r.toplam_tutar)),
                    }
                )
        export_qs = urlencode(ReportService._serialize_spec_params(spec, include_page=False))
        chips = ReportService._build_chips(spec, partner_name_map or {})
        return {
            "total_rows": agg["total_rows"],
            "total_fis": agg["total_fis"],
            "grand_total": agg["grand_total"],
            "unit_totals": agg["unit_totals"],
            "period_label": ReportService._format_period_label(spec),
            "active_filter_count": ReportService._count_drawer_filters(spec),
            "chip_labels": [c["label"] for c in chips],
            "export_qs": export_qs,
            "sample_rows": sample_rows,
        }

    @staticmethod
    def get_excel_payload(params) -> dict:
        spec = ReportService.build_filter_spec(params)
        sonuclar = ReportService._query_rows(spec)

        json_data = []
        toplam_genel = Decimal("0.00")
        for r in sonuclar:
            toplam_genel += round_money(r.toplam_tutar)
            json_data.append(
                {
                    "Fiş No": sanitize_excel_cell(r.doc_no or f"#{r.fis_id}"),
                    "Tarih": r.tarih.strftime("%d.%m.%Y") if hasattr(r.tarih, "strftime") else r.tarih,
                    "Sevkiyat Fiş No": sanitize_excel_cell(r.sevk_yeri_fis_no),
                    "Sevk Eden Cari": sanitize_excel_cell(r.cari),
                    "Fabrika": sanitize_excel_cell(r.fabrika),
                    "Plaka No": sanitize_excel_cell(r.plaka_no),
                    "Ağaç Cinsi": sanitize_excel_cell(t_domain("wood", r.agac_cinsi)),
                    "Çap": sanitize_excel_cell(t_domain("diameter", r.cap)),
                    "Miktar": float(round_qty(r.miktar)),
                    "Birim": sanitize_excel_cell(t_domain("unit", r.birim)),
                    "Birim Fiyat": float(round_money(r.birim_fiyat)),
                    "Toplam Tutar": float(round_money(r.toplam_tutar)),
                }
            )

        baslangic = spec["baslangic"]
        bitis = spec["bitis"]
        if baslangic and bitis:
            filename = f"WoodERP_Rapor_{baslangic}_{bitis}.xlsx"
        else:
            filename = "WoodERP_Rapor_Tumu.xlsx"

        return {
            "filename": filename,
            "range_capped": False,
            "period": {
                "start": str(baslangic) if baslangic else None,
                "end": str(bitis) if bitis else None,
            },
            "unit_totals": ReportService._summarize_units(sonuclar),
            "grand_total": float(round_money(toplam_genel)),
            "data": json_data,
        }

    @staticmethod
    def get_pdf_context(params) -> dict:
        spec = ReportService.build_filter_spec(params)
        sonuclar = ReportService._query_rows(spec)

        cari_isim = t("common.all")
        fabrika_isim = t("common.all")
        if spec["cari_kodlari"]:
            partners = Partner.query.filter(
                Partner.firma_kodu.in_(spec["cari_kodlari"]), Partner.partner_type == "cari"
            ).all()
            name_map = {p.firma_kodu: p.firma_adi for p in partners}
            cari_isim = ", ".join(name_map.get(c, c) for c in spec["cari_kodlari"])
        elif spec["cari_adi"]:
            cari_isim = spec["cari_adi"]

        if spec["fabrika_kodlari"]:
            partners = Partner.query.filter(
                Partner.firma_kodu.in_(spec["fabrika_kodlari"]), Partner.partner_type == "fabrika"
            ).all()
            name_map = {p.firma_kodu: p.firma_adi for p in partners}
            fabrika_isim = ", ".join(name_map.get(c, c) for c in spec["fabrika_kodlari"])
        elif spec["fabrika_adi"]:
            fabrika_isim = spec["fabrika_adi"]

        ek_filtreler = []
        if spec["agac_cinsleri"]:
            ek_filtreler.append(
                f"{t('raporlar.filter_product')}: "
                + ", ".join(t_domain("wood", w) for w in spec["agac_cinsleri"])
            )
        if spec["caplar"]:
            ek_filtreler.append(
                f"{t('raporlar.filter_diameter')}: "
                + ", ".join(t_domain("diameter", c) for c in spec["caplar"])
            )
        if spec["birimler"]:
            ek_filtreler.append(
                f"{t('raporlar.filter_unit')}: "
                + ", ".join(t_domain("unit", b) for b in spec["birimler"])
            )
        if spec["stok_durumu"]:
            ek_filtreler.append(
                f"{t('raporlar.filter_stock_status')}: {t(_STOCK_STATUS_KEYS[spec['stok_durumu']])}"
            )
        if spec["plaka"]:
            ek_filtreler.append(f"{t('fis.label_plate')}: {spec['plaka']}")
        if spec["q"]:
            ek_filtreler.append(f"{t('raporlar.search_chip')}: {spec['q']}")

        islenmis_sonuclar = []
        toplam_genel = Decimal("0.00")
        for res in sonuclar:
            row_total = round_money(res.toplam_tutar)
            islenmis_sonuclar.append(
                {
                    "id": res.fis_id,
                    "doc_no": res.doc_no,
                    "tarih": res.tarih,
                    "cari": res.cari,
                    "fabrika": res.fabrika,
                    "plaka_no": res.plaka_no,
                    "agac_cinsi": res.agac_cinsi,
                    "cap": res.cap,
                    "miktar": float(round_qty(res.miktar)),
                    "birim": res.birim,
                    "birim_fiyat": float(round_money(res.birim_fiyat)),
                    "toplam_tutar": float(row_total),
                }
            )
            toplam_genel += row_total

        return {
            "sonuclar": islenmis_sonuclar,
            "baslangic": spec["baslangic"],
            "bitis": spec["bitis"],
            "range_capped": False,
            "cari_isim": cari_isim,
            "fabrika_isim": fabrika_isim,
            "ek_filtreler": ek_filtreler,
            "birim_ozeti": ReportService._summarize_units(sonuclar),
            "toplam_genel": float(round_money(toplam_genel)),
            "simdi": get_istanbul_time(),
        }

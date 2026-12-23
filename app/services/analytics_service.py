from datetime import date, timedelta
from decimal import Decimal
from dateutil.relativedelta import relativedelta
from sqlalchemy import func
from sqlalchemy.orm import joinedload
from app.extensions import db
from app.i18n import get_months, t_domain
from app.models import (
    AuditLog,
    Fis,
    FisDetayi,
    GelecekStok,
    MevcutStok,
    Partner,
    Product,
)
from app.services.stok_service import StokService
from app.utils import istanbul_today, round_money, round_qty


class AnalyticsService:
    """Endustri muhendisligi odakli ERP gosterge paneli, ABC/Pareto ve stok yeterlilik servisi."""

    @staticmethod
    def get_inventory_health() -> list[dict]:
        """Her mevcut stok kalemi icin 30 gunluk tuketim hizina gore yeterlilik gunu ve kritik durum hesaplar."""
        bugun = istanbul_today()
        bas_30 = bugun - timedelta(days=30)

        # Son 30 gundeki aktif cikis (tuketim/sevkiyat) hizi (cari + urun + birim bazli)
        tuketim_rows = (
            db.session.query(
                Fis.cari_kodu,
                FisDetayi.agac_cinsi,
                FisDetayi.birim,
                func.coalesce(func.sum(FisDetayi.miktar), 0).label("toplam_cikis"),
            )
            .join(Fis, Fis.id == FisDetayi.fis_id)
            .filter(
                Fis.aktif_mi.is_(True),
                Fis.cari_kodu.isnot(None),
                Fis.tarih >= bas_30,
                Fis.tarih <= bugun,
                FisDetayi.stok_disi.is_(False),
            )
            .group_by(Fis.cari_kodu, FisDetayi.agac_cinsi, FisDetayi.birim)
            .all()
        )
        tuketim_map = {
            (r.cari_kodu, r.agac_cinsi, r.birim): round_qty(r.toplam_cikis or 0)
            for r in tuketim_rows
        }

        # Gelecek taahhut (bekliyor) toplami
        gelecek_rows = (
            db.session.query(
                GelecekStok.cari_kodu,
                GelecekStok.kalem,
                GelecekStok.birim,
                func.coalesce(func.sum(GelecekStok.miktar), 0).label("toplam_gelen"),
            )
            .filter(GelecekStok.durum == "bekliyor")
            .group_by(GelecekStok.cari_kodu, GelecekStok.kalem, GelecekStok.birim)
            .all()
        )
        gelecek_map = {
            (r.cari_kodu, r.kalem, r.birim): round_qty(r.toplam_gelen or 0)
            for r in gelecek_rows
        }

        stoklar = (
            MevcutStok.query.options(
                joinedload(MevcutStok.cari), joinedload(MevcutStok.product)
            )
            .order_by(MevcutStok.miktar.asc())
            .all()
        )

        items = []
        for s in stoklar:
            miktar = round_qty(s.miktar)
            effective_min = Decimal("0")
            min_stock_unit_mismatch = False
            if s.min_stok is not None:
                effective_min = round_qty(s.min_stok)
            elif s.product and s.product.min_stock_level is not None:
                # Birim duyarli kontrol: Ton ile m3/Ster/Kg asla birbirine karsilastirilmaz.
                if s.product.default_unit == s.birim:
                    effective_min = round_qty(s.product.min_stock_level)
                elif round_qty(s.product.min_stock_level) > 0:
                    min_stock_unit_mismatch = True

            cikis_30 = tuketim_map.get((s.cari_kodu, s.kalem, s.birim), Decimal("0"))
            daily_rate = cikis_30 / Decimal("30") if cikis_30 > 0 else Decimal("0")
            days_of_supply = (
                round(float(miktar / daily_rate), 1) if daily_rate > 0 else None
            )
            incoming = gelecek_map.get((s.cari_kodu, s.kalem, s.birim), Decimal("0"))

            if miktar <= 0 or (effective_min > 0 and miktar < effective_min):
                status = "critical"
            elif (
                (effective_min > 0 and miktar <= effective_min * Decimal("1.35"))
                or (days_of_supply is not None and days_of_supply < 14)
            ):
                status = "warning"
            elif daily_rate == 0:
                status = "idle"
            else:
                status = "healthy"

            items.append(
                {
                    "id": s.id,
                    "cari_kodu": s.cari_kodu,
                    "cari_adi": s.cari.firma_adi if s.cari else s.cari_kodu,
                    "kalem": s.kalem,
                    "kalem_label": t_domain("wood", s.kalem),
                    "birim": s.birim,
                    "birim_label": t_domain("unit", s.birim),
                    "miktar": float(miktar),
                    "min_stok": float(effective_min),
                    "min_stock_unit_mismatch": min_stock_unit_mismatch,
                    "default_unit": s.product.default_unit if s.product else s.birim,
                    "daily_rate": round(float(daily_rate), 2),
                    "cikis_30": float(cikis_30),
                    "incoming": float(incoming),
                    "days_of_supply": days_of_supply,
                    "status": status,
                }
            )

        order = {"critical": 0, "warning": 1, "healthy": 2, "idle": 3}
        items.sort(
            key=lambda x: (
                order.get(x["status"], 9),
                x["days_of_supply"] if x["days_of_supply"] is not None else 99999,
                x["miktar"],
            )
        )
        return items

    @staticmethod
    def get_stock_status_map() -> dict[int, dict]:
        """Stoklar sayfasindaki satir rozetleri icin `mevcut_stok.id -> saglik` eslemesi."""
        return {item["id"]: item for item in AnalyticsService.get_inventory_health()}

    @staticmethod
    def get_monthly_trend(months: int = 6) -> list[dict]:
        bugun = istanbul_today()
        month_names = get_months()
        series = []

        first_month = bugun.replace(day=1) - relativedelta(months=months - 1)
        rows = (
            db.session.query(
                Fis.tarih,
                Fis.id,
                Fis.toplam_tutar,
            )
            .filter(Fis.aktif_mi.is_(True), Fis.tarih >= first_month, Fis.tarih <= bugun)
            .all()
        )

        buckets: dict[tuple[int, int], dict] = {}
        for i in range(months):
            dt = first_month + relativedelta(months=i)
            buckets[(dt.year, dt.month)] = {
                "label": f"{month_names[dt.month][:3]} {str(dt.year)[2:]}",
                "full_label": f"{month_names[dt.month]} {dt.year}",
                "volume": Decimal("0.00"),
                "count": 0,
            }

        for r in rows:
            key = (r.tarih.year, r.tarih.month)
            if key in buckets:
                buckets[key]["volume"] += round_money(r.toplam_tutar or 0)
                buckets[key]["count"] += 1

        max_vol = max((b["volume"] for b in buckets.values()), default=Decimal("0"))
        for b in buckets.values():
            vol_f = float(round_money(b["volume"]))
            pct = round((float(b["volume"]) / float(max_vol)) * 100, 1) if max_vol > 0 else 0
            series.append(
                {
                    "label": b["label"],
                    "full_label": b["full_label"],
                    "volume": vol_f,
                    "count": b["count"],
                    "bar_pct": pct,
                }
            )
        return series

    @staticmethod
    def get_abc_analysis(dimension: str = "product", days: int | None = None) -> dict:
        """Endustri muhendisligi ABC / Pareto (80/15/5) analizi."""
        bugun = istanbul_today()
        q = (
            db.session.query(
                FisDetayi.agac_cinsi.label("product"),
                func.coalesce(Fis.cari_kodu, "MANUEL").label("partner_code"),
                Fis.sevk_eden_cari.label("partner_name"),
                func.coalesce(Fis.fabrika_kodu, "MANUEL").label("factory_code"),
                Fis.sevk_yeri_fabrika.label("factory_name"),
                func.sum(FisDetayi.toplam_tutar).label("volume"),
                func.count(func.distinct(Fis.id)).label("shipments"),
            )
            .join(Fis, Fis.id == FisDetayi.fis_id)
            .filter(Fis.aktif_mi.is_(True))
        )
        if days and days > 0:
            q = q.filter(Fis.tarih >= bugun - timedelta(days=days), Fis.tarih <= bugun)

        if dimension == "cari":
            q = q.group_by("partner_code", Fis.sevk_eden_cari)
        elif dimension == "fabrika":
            q = q.group_by("factory_code", Fis.sevk_yeri_fabrika)
        else:
            dimension = "product"
            q = q.group_by(FisDetayi.agac_cinsi)

        raw_rows = q.all()

        # N+1 onleme: tum partner kodlarini tek sorguda cek
        partner_codes: set[str] = set()
        if dimension == "cari":
            partner_codes = {r.partner_code for r in raw_rows if r.partner_code != "MANUEL"}
        elif dimension == "fabrika":
            partner_codes = {r.factory_code for r in raw_rows if r.factory_code != "MANUEL"}
        partner_name_map: dict[str, str] = {}
        if partner_codes:
            partners = Partner.query.filter(Partner.firma_kodu.in_(partner_codes)).all()
            partner_name_map = {p.firma_kodu: p.firma_adi for p in partners}

        # Partner kodu ile ayni firmayi tekille (isim guncelleme varsa bile tek satir)
        merged: dict[str, dict] = {}
        for r in raw_rows:
            vol = round_money(r.volume or 0)
            if dimension == "cari":
                key = r.partner_code if r.partner_code != "MANUEL" else r.partner_name
                label = partner_name_map.get(r.partner_code, r.partner_name) if r.partner_code != "MANUEL" else r.partner_name
                code = r.partner_code
            elif dimension == "fabrika":
                key = r.factory_code if r.factory_code != "MANUEL" else r.factory_name
                label = partner_name_map.get(r.factory_code, r.factory_name) if r.factory_code != "MANUEL" else r.factory_name
                code = r.factory_code
            else:
                key = r.product
                label = t_domain("wood", r.product)
                code = r.product

            if key not in merged:
                merged[key] = {"key": key, "code": code, "label": label, "volume": Decimal("0"), "shipments": 0}
            merged[key]["volume"] += vol
            merged[key]["shipments"] += int(r.shipments or 0)

        sorted_items = sorted(merged.values(), key=lambda x: x["volume"], reverse=True)
        total_volume = sum((x["volume"] for x in sorted_items), Decimal("0"))

        rows = []
        cumulative = Decimal("0")
        class_counts = {"A": 0, "B": 0, "C": 0}
        for idx, item in enumerate(sorted_items, start=1):
            share_pct = (
                float(item["volume"] / total_volume * 100) if total_volume > 0 else 0.0
            )
            prev_cum_pct = (
                float(cumulative / total_volume * 100) if total_volume > 0 else 0.0
            )
            cumulative += item["volume"]
            cum_pct = (
                float(cumulative / total_volume * 100) if total_volume > 0 else 0.0
            )
            # Ilk kalem %80'i asarsa yine A sinifi kabul edilir (klasik Pareto kurali).
            if prev_cum_pct < 80.0:
                abc_class = "A"
            elif prev_cum_pct < 95.0:
                abc_class = "B"
            else:
                abc_class = "C"
            class_counts[abc_class] += 1

            rows.append(
                {
                    "rank": idx,
                    "code": item["code"],
                    "label": item["label"],
                    "volume": float(round_money(item["volume"])),
                    "shipments": item["shipments"],
                    "share_pct": round(share_pct, 2),
                    "cumulative_pct": round(min(100.0, cum_pct), 2),
                    "abc_class": abc_class,
                }
            )

        return {
            "dimension": dimension,
            "days": days,
            "total_volume": float(round_money(total_volume)),
            "class_counts": class_counts,
            "rows": rows,
        }

    @staticmethod
    def get_dashboard_summary() -> dict:
        bugun = istanbul_today()
        bu_ay_bas = bugun.replace(day=1)
        gecen_ay_son = bu_ay_bas - timedelta(days=1)
        gecen_ay_bas = gecen_ay_son.replace(day=1)

        # Bu ay aktif fis ozet
        bu_ay_q = db.session.query(
            func.coalesce(func.sum(Fis.toplam_tutar), 0),
            func.count(Fis.id),
        ).filter(Fis.aktif_mi.is_(True), Fis.tarih >= bu_ay_bas, Fis.tarih <= bugun).first()
        bu_ay_hacim = round_money(bu_ay_q[0] or 0)
        bu_ay_fis_sayisi = int(bu_ay_q[1] or 0)

        gecen_ay_q = db.session.query(
            func.coalesce(func.sum(Fis.toplam_tutar), 0),
            func.count(Fis.id),
        ).filter(
            Fis.aktif_mi.is_(True), Fis.tarih >= gecen_ay_bas, Fis.tarih <= gecen_ay_son
        ).first()
        gecen_ay_hacim = round_money(gecen_ay_q[0] or 0)

        if gecen_ay_hacim > 0:
            hacim_delta_pct = round(
                float((bu_ay_hacim - gecen_ay_hacim) / gecen_ay_hacim * 100), 1
            )
        elif bu_ay_hacim > 0:
            hacim_delta_pct = 100.0
        else:
            hacim_delta_pct = 0.0

        # Bu ay birim bazli sevkiyat ozeti
        unit_rows = (
            db.session.query(
                FisDetayi.birim,
                func.coalesce(func.sum(FisDetayi.miktar), 0).label("qty"),
            )
            .join(Fis, Fis.id == FisDetayi.fis_id)
            .filter(Fis.aktif_mi.is_(True), Fis.tarih >= bu_ay_bas, Fis.tarih <= bugun)
            .group_by(FisDetayi.birim)
            .all()
        )
        bu_ay_birimler = [
            {"birim": r.birim, "label": t_domain("unit", r.birim), "miktar": float(round_qty(r.qty or 0))}
            for r in sorted(unit_rows, key=lambda x: x.birim)
        ]

        bekleyen_onay = StokService.pending_notifications_query(bugun).count()
        aktif_cari = Partner.query.filter_by(partner_type="cari", aktif_mi=True).count()
        aktif_fabrika = Partner.query.filter_by(partner_type="fabrika", aktif_mi=True).count()
        aktif_fis_toplam = Fis.query.filter(Fis.aktif_mi.is_(True)).count()
        aktif_urun = Product.query.filter_by(is_active=True).count()

        stok_saglik = AnalyticsService.get_inventory_health()
        kritik_stoklar = [i for i in stok_saglik if i["status"] in ("critical", "warning")]

        yaklasan_teslimatlar = (
            GelecekStok.query.options(joinedload(GelecekStok.cari))
            .filter(
                GelecekStok.durum == "bekliyor",
                GelecekStok.teslim_tarihi <= bugun + timedelta(days=10),
            )
            .order_by(GelecekStok.teslim_tarihi.asc())
            .limit(5)
            .all()
        )

        son_fisler = (
            Fis.query.options(
                joinedload(Fis.cari),
                joinedload(Fis.fabrika),
                joinedload(Fis.bildirimler),
            )
            .filter(Fis.aktif_mi.is_(True))
            .order_by(Fis.tarih.desc(), Fis.id.desc())
            .limit(6)
            .all()
        )

        son_aktiviteler = (
            AuditLog.query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(8)
            .all()
        )

        trend = AnalyticsService.get_monthly_trend(6)
        top_products = AnalyticsService.get_abc_analysis("product", days=90)["rows"][:5]
        top_cariler = AnalyticsService.get_abc_analysis("cari", days=90)["rows"][:5]

        return {
            "bugun": bugun,
            "bu_ay_hacim": float(bu_ay_hacim),
            "gecen_ay_hacim": float(gecen_ay_hacim),
            "hacim_delta_pct": hacim_delta_pct,
            "bu_ay_fis_sayisi": bu_ay_fis_sayisi,
            "bu_ay_birimler": bu_ay_birimler,
            "bekleyen_onay": bekleyen_onay,
            "aktif_cari": aktif_cari,
            "aktif_fabrika": aktif_fabrika,
            "aktif_fis_toplam": aktif_fis_toplam,
            "aktif_urun": aktif_urun,
            "kritik_stok_sayisi": sum(1 for i in stok_saglik if i["status"] == "critical"),
            "uyari_stok_sayisi": sum(1 for i in stok_saglik if i["status"] == "warning"),
            "kritik_stoklar": kritik_stoklar[:5],
            "yaklasan_teslimatlar": yaklasan_teslimatlar,
            "son_fisler": son_fisler,
            "son_aktiviteler": son_aktiviteler,
            "trend": trend,
            "top_products": top_products,
            "top_cariler": top_cariler,
            "avg_fis_tutari": float(round_money(bu_ay_hacim / bu_ay_fis_sayisi)) if bu_ay_fis_sayisi > 0 else 0.0,
        }

import math
from datetime import datetime
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import Cari, Fis, GelecekStok, MevcutStok, StokBildirim
from app.utils import istanbul_today


def _parse_positive_float(value, field_label: str) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(t("validation.required", field=field_label))
    try:
        raw = str(value).strip().replace(",", ".")
        num = float(raw)
    except (TypeError, ValueError):
        raise ValidationError(t("validation.must_be_valid_number", field=field_label))
    if not math.isfinite(num) or num <= 0:
        raise ValidationError(t("validation.must_be_positive_finite", field=field_label))
    return num


def _parse_required_str(value, field_label: str) -> str:
    text = (value or "").strip() if isinstance(value, str) else ""
    if not text:
        raise ValidationError(t("validation.required", field=field_label))
    return text


class StokService:
    @staticmethod
    def pending_notifications_query(as_of_date=None):
        bugun = as_of_date or istanbul_today()
        return (
            StokBildirim.query.outerjoin(Fis, StokBildirim.fis_id == Fis.id)
            .filter(
                StokBildirim.durum == "bekliyor",
                db.or_(
                    StokBildirim.fis_id.is_(None),
                    db.and_(Fis.aktif_mi.is_(True), Fis.tarih <= bugun),
                ),
            )
        )

    @staticmethod
    def process_future_stocks():
        bugun = istanbul_today()
        zamani_gelenler = GelecekStok.query.filter(
            GelecekStok.durum == "bekliyor",
            GelecekStok.teslim_tarihi <= bugun,
        ).all()
        if not zamani_gelenler:
            return

        aktif_bildirimler = StokBildirim.query.filter(
            StokBildirim.durum.in_(["bekliyor", "reddedildi"]),
            StokBildirim.gelecek_stok_id.isnot(None),
        ).all()
        aktif_gelecek_stok_idleri = {b.gelecek_stok_id for b in aktif_bildirimler}

        yeni_bildirimler = []
        for g in zamani_gelenler:
            if g.id not in aktif_gelecek_stok_idleri:
                yeni_bildirimler.append(
                    StokBildirim(
                        tip="ekleme",
                        cari_kodu=g.cari_kodu,
                        kalem=g.kalem,
                        islem_miktari=g.miktar,
                        birim=g.birim,
                        durum="bekliyor",
                        gelecek_stok_id=g.id,
                    )
                )
        if yeni_bildirimler:
            db.session.add_all(yeni_bildirimler)
            db.session.commit()

    @staticmethod
    def approve_notification(bildirim_id: int) -> bool:
        bildirim = db.session.get(StokBildirim, bildirim_id)
        if not bildirim:
            raise EntityNotFoundError(t("validation.notif_not_found"))
        if bildirim.durum != "bekliyor":
            return False

        mevcut = MevcutStok.query.filter_by(
            cari_kodu=bildirim.cari_kodu,
            kalem=bildirim.kalem,
            birim=bildirim.birim,
        ).first()

        if bildirim.tip == "dusum":
            if mevcut:
                gercek_dusus = min(mevcut.miktar, bildirim.islem_miktari)
                mevcut.miktar = round(max(0.0, mevcut.miktar - gercek_dusus), 4)
                bildirim.uygulanan_miktar = gercek_dusus
            else:
                db.session.add(
                    MevcutStok(
                        cari_kodu=bildirim.cari_kodu,
                        kalem=bildirim.kalem,
                        miktar=0.0,
                        birim=bildirim.birim,
                    )
                )
                bildirim.uygulanan_miktar = 0.0
        elif bildirim.tip == "ekleme":
            if mevcut:
                mevcut.miktar = round(mevcut.miktar + bildirim.islem_miktari, 4)
            else:
                db.session.add(
                    MevcutStok(
                        cari_kodu=bildirim.cari_kodu,
                        kalem=bildirim.kalem,
                        miktar=round(bildirim.islem_miktari, 4),
                        birim=bildirim.birim,
                    )
                )
            bildirim.uygulanan_miktar = bildirim.islem_miktari

        bildirim.durum = "onaylandi"
        if bildirim.gelecek_stok_id:
            g_stok = db.session.get(GelecekStok, bildirim.gelecek_stok_id)
            if g_stok:
                g_stok.durum = "teslim_alindi"

        db.session.commit()
        return True

    @staticmethod
    def reject_notification(bildirim_id: int) -> bool:
        bildirim = db.session.get(StokBildirim, bildirim_id)
        if not bildirim:
            raise EntityNotFoundError(t("validation.notif_not_found"))
        if bildirim.durum != "bekliyor":
            return False

        bildirim.durum = "reddedildi"
        db.session.commit()
        return True

    @staticmethod
    def _validate_cari(cari_kodu: str) -> str:
        kod = _parse_required_str(cari_kodu, t("validation.field_cari_select"))
        if not db.session.get(Cari, kod):
            raise ValidationError(t("validation.cari_not_found"))
        return kod

    @staticmethod
    def add_manual_stock(veri):
        cari_kodu = StokService._validate_cari(veri.get("cari_kodu"))
        kalem = _parse_required_str(veri.get("kalem"), t("validation.field_wood_type"))
        birim = _parse_required_str(veri.get("birim", "Ton"), t("validation.field_unit"))
        miktar = _parse_positive_float(veri.get("miktar"), t("validation.field_quantity"))

        mevcut = MevcutStok.query.filter_by(
            cari_kodu=cari_kodu, kalem=kalem, birim=birim
        ).first()
        if mevcut:
            mevcut.miktar = round(mevcut.miktar + miktar, 4)
        else:
            db.session.add(
                MevcutStok(cari_kodu=cari_kodu, kalem=kalem, miktar=miktar, birim=birim)
            )
        db.session.commit()

    @staticmethod
    def add_future_stock(veri):
        cari_kodu = StokService._validate_cari(veri.get("cari_kodu"))
        kalem = _parse_required_str(veri.get("kalem"), t("validation.field_wood_type"))
        birim = _parse_required_str(veri.get("birim", "Ton"), t("validation.field_unit"))
        miktar = _parse_positive_float(veri.get("miktar"), t("validation.field_quantity"))

        teslim_tarihi_str = (veri.get("teslim_tarihi") or "").strip()
        if teslim_tarihi_str:
            try:
                tarih = datetime.strptime(teslim_tarihi_str, "%Y-%m-%d").date()
            except ValueError:
                raise ValidationError(t("validation.invalid_delivery_date"))
        else:
            tarih = istanbul_today()

        db.session.add(
            GelecekStok(
                cari_kodu=cari_kodu,
                kalem=kalem,
                miktar=miktar,
                birim=birim,
                teslim_tarihi=tarih,
                durum="bekliyor",
            )
        )
        db.session.commit()

    @staticmethod
    def delete_stock(tip: str, stock_id: int):
        if tip == "mevcut":
            kayit = db.session.get(MevcutStok, stock_id)
            if not kayit:
                raise EntityNotFoundError(t("validation.current_stock_not_found"))
        elif tip == "gelecek":
            kayit = db.session.get(GelecekStok, stock_id)
            if not kayit:
                raise EntityNotFoundError(t("validation.future_stock_not_found"))
            StokBildirim.query.filter(
                StokBildirim.gelecek_stok_id == kayit.id,
                StokBildirim.durum.in_(["bekliyor", "reddedildi"]),
            ).delete(synchronize_session=False)
            StokBildirim.query.filter(
                StokBildirim.gelecek_stok_id == kayit.id,
                StokBildirim.durum == "onaylandi",
            ).update({"gelecek_stok_id": None}, synchronize_session=False)
        else:
            raise ValidationError(t("validation.invalid_stock_type"))

        db.session.delete(kayit)
        db.session.commit()

    @staticmethod
    def update_stock(tip: str, stock_id: int, veri):
        if tip not in ("mevcut", "gelecek"):
            raise ValidationError(t("validation.invalid_stock_type"))

        cari_kodu = StokService._validate_cari(veri.get("cari_kodu"))
        kalem = _parse_required_str(veri.get("kalem"), t("validation.field_wood_type"))
        birim = _parse_required_str(veri.get("birim", "Ton"), t("validation.field_unit"))
        miktar = _parse_positive_float(veri.get("miktar"), t("validation.field_quantity"))

        if tip == "mevcut":
            kayit = db.session.get(MevcutStok, stock_id)
            if not kayit:
                raise EntityNotFoundError(t("validation.current_stock_not_found"))
            cakisan = MevcutStok.query.filter(
                MevcutStok.cari_kodu == cari_kodu,
                MevcutStok.kalem == kalem,
                MevcutStok.birim == birim,
                MevcutStok.id != stock_id,
            ).first()
            if cakisan:
                raise ValidationError(t("validation.duplicate_current_stock"))
            kayit.cari_kodu = cari_kodu
            kayit.kalem = kalem
            kayit.miktar = miktar
            kayit.birim = birim
            db.session.commit()
            return

        kayit = db.session.get(GelecekStok, stock_id)
        if not kayit:
            raise EntityNotFoundError(t("validation.future_stock_not_found"))
        kayit.cari_kodu = cari_kodu
        kayit.kalem = kalem
        kayit.miktar = miktar
        kayit.birim = birim

        teslim_tarihi_str = (veri.get("teslim_tarihi") or "").strip()
        if teslim_tarihi_str:
            try:
                kayit.teslim_tarihi = datetime.strptime(teslim_tarihi_str, "%Y-%m-%d").date()
            except ValueError:
                raise ValidationError(t("validation.invalid_delivery_date"))

        bildirim = StokBildirim.query.filter(
            StokBildirim.gelecek_stok_id == kayit.id,
            StokBildirim.durum.in_(["bekliyor", "reddedildi"]),
        ).first()
        if bildirim:
            if kayit.teslim_tarihi > istanbul_today():
                db.session.delete(bildirim)
            else:
                if bildirim.durum == "reddedildi":
                    bildirim.durum = "bekliyor"
                bildirim.cari_kodu = kayit.cari_kodu
                bildirim.kalem = kayit.kalem
                bildirim.islem_miktari = kayit.miktar
                bildirim.birim = kayit.birim

        db.session.commit()

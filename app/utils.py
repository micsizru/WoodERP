import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from dateutil.relativedelta import relativedelta
import pytz
from app.exceptions import ValidationError
from app.i18n import t

_MONEY_Q = Decimal("0.01")
_QTY_Q = Decimal("0.0001")
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def get_istanbul_time() -> datetime:
    return datetime.now(pytz.timezone("Europe/Istanbul"))


def get_istanbul_naive() -> datetime:
    """SQLite ile tutarli zaman damgasi icin Istanbul yerel saatini naive datetime olarak dondurur."""
    return get_istanbul_time().replace(tzinfo=None, microsecond=0)


def istanbul_today() -> date:
    return get_istanbul_time().date()


def to_decimal(value, default: Decimal | None = Decimal("0")) -> Decimal:
    if value is None or value == "":
        if default is None:
            raise ValidationError(t("validation.invalid_json_body"))
        return default
    if isinstance(value, Decimal):
        return value
    try:
        raw = str(value).strip().replace(",", ".")
        dec = Decimal(raw)
    except (InvalidOperation, ValueError, TypeError):
        if default is not None:
            return default
        raise ValueError(f"Gecersiz ondalik deger: {value!r}")
    if not dec.is_finite():
        raise ValueError(f"Sonlu olmayan deger: {value!r}")
    return dec


def round_money(value) -> Decimal:
    return to_decimal(value).quantize(_MONEY_Q, rounding=ROUND_HALF_UP)


def round_qty(value) -> Decimal:
    return to_decimal(value).quantize(_QTY_Q, rounding=ROUND_HALF_UP)


def sanitize_excel_cell(value):
    """Excel formul enjeksiyonunu (=, +, -, @, tab, cr) onler."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def sanitize_filename(name: str, fallback: str = "dosya") -> str:
    """Dosya indirme adlarindaki gecersiz ve yol-gecis karakterlerini temizler."""
    raw = (name or "").strip()
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ ", "cgiosuCGIOSU_")
    raw = raw.translate(tr_map)
    cleaned = _SAFE_FILENAME_RE.sub("_", raw).strip("._-")
    return cleaned[:80] if cleaned else fallback


def tarih_araligi_hesapla(filtre, baslangic_str=None, bitis_str=None):
    bugun = istanbul_today()

    if not filtre or filtre in ("tumu", "god_mode"):
        return None, None

    if filtre == "bugun":
        return bugun, bugun

    if filtre == "son_3_gun":
        return bugun - timedelta(days=2), bugun

    if filtre == "son_hafta":
        return bugun - timedelta(days=6), bugun

    if filtre == "bu_hafta":
        pazartesi = bugun - timedelta(days=bugun.weekday())
        return pazartesi, bugun

    if filtre == "onceki_hafta":
        bu_pazartesi = bugun - timedelta(days=bugun.weekday())
        onceki_pazartesi = bu_pazartesi - timedelta(days=7)
        onceki_pazar = bu_pazartesi - timedelta(days=1)
        return onceki_pazartesi, onceki_pazar

    if filtre == "son_ay":
        bir_ay_once = bugun - relativedelta(months=1)
        return bir_ay_once, bugun

    if filtre.startswith("yil_"):
        try:
            yil = int(filtre.split("_")[1])
            return date(yil, 1, 1), date(yil, 12, 31)
        except (IndexError, ValueError):
            raise ValidationError(t("validation.invalid_year_filter"))

    if filtre.startswith("ay_"):
        try:
            parcalar = filtre.split("_")
            yil, ay = int(parcalar[1]), int(parcalar[2])
            son_gun = calendar.monthrange(yil, ay)[1]
            return date(yil, ay, 1), date(yil, ay, son_gun)
        except (IndexError, ValueError, calendar.IllegalMonthError):
            raise ValidationError(t("validation.invalid_month_filter"))

    if filtre.startswith("hafta_"):
        try:
            parcalar = filtre.split("_")
            yil, ay, hafta_no = int(parcalar[1]), int(parcalar[2]), int(parcalar[3])
            if hafta_no < 1:
                raise ValueError("Hafta numarasi 1 veya buyuk olmalidir.")
            son_gun = calendar.monthrange(yil, ay)[1]
        except (IndexError, ValueError, calendar.IllegalMonthError):
            raise ValidationError(t("validation.invalid_week_filter"))

        ayin_ilk_gunu = date(yil, ay, 1)
        ayin_sonu = date(yil, ay, son_gun)
        # 1. hafta: ayin 1'inden ilk Pazar'a kadar (Pazartesi baslamiyorsa bile ilk gunler dusmez)
        ilk_pazar = ayin_ilk_gunu + timedelta(days=(6 - ayin_ilk_gunu.weekday()))
        if hafta_no == 1:
            return ayin_ilk_gunu, min(ilk_pazar, ayin_sonu)

        hafta_baslangic = ilk_pazar + timedelta(days=1) + timedelta(weeks=hafta_no - 2)
        if hafta_baslangic > ayin_sonu:
            raise ValidationError(t("validation.week_not_in_month"))
        hafta_bitis = min(hafta_baslangic + timedelta(days=6), ayin_sonu)
        return hafta_baslangic, hafta_bitis

    if filtre == "ozel":
        if not baslangic_str or not bitis_str:
            raise ValidationError(t("validation.custom_dates_required"))
        try:
            baslangic = datetime.strptime(baslangic_str, "%Y-%m-%d").date()
            bitis = datetime.strptime(bitis_str, "%Y-%m-%d").date()
        except ValueError:
            raise ValidationError(t("validation.invalid_date_format"))
        if baslangic > bitis:
            raise ValidationError(t("validation.start_after_end"))
        return baslangic, bitis

    raise ValidationError(t("validation.unknown_report_filter", filter=filtre))


def yeni_firma_kodu_uret(tur: str, partner_model=None) -> str:
    """Monotonik sira servisi uzerinden yeniden kullanilmayan benzersiz cari/fabrika kodu uretir."""
    from app.services.sequence_service import SequenceService

    series_key = "CARI" if tur == "cari" else "FABRIKA"
    return SequenceService.next_code(series_key)

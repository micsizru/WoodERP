import calendar
from datetime import datetime, date, timedelta
from dateutil.relativedelta import relativedelta
import pytz
from app.exceptions import ValidationError
from app.i18n import t


def get_istanbul_time():
    return datetime.now(pytz.timezone("Europe/Istanbul"))


def istanbul_today():
    return get_istanbul_time().date()


def sanitize_excel_cell(value):
    """Excel formül enjeksiyonunu (=, +, -, @, tab, cr) önler."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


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
                raise ValueError("Hafta numarası 1 veya büyük olmalıdır.")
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


def yeni_firma_kodu_uret(tur, Cari, Fabrika):
    if tur == "cari":
        mevcutlar = Cari.query.with_entities(Cari.firma_kodu).all()
        prefix = "C-"
    else:
        mevcutlar = Fabrika.query.with_entities(Fabrika.firma_kodu).all()
        prefix = "F-"

    max_num = 0
    for (kod,) in mevcutlar:
        if kod and kod.startswith(prefix):
            try:
                num = int(kod.split("-")[1])
                if num > max_num:
                    max_num = num
            except (IndexError, ValueError):
                continue

    return f"{prefix}{max_num + 1:03d}"

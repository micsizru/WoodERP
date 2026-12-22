# Varsayilan anaveri tohumlari (ilk kurulum ve bos veritabani icin).
# Uygulama calisirken aktif liste veritabanindaki `product` ve `dimension_option` tablolarindan okunur.

AGAC_CINSLERI = [
    "Kayın Odun",
    "Çam Odun",
    "Çam Odun (Yanık Saha)",
    "Meşe Odun",
    "Kavak Odun",
    "Orman Kavağı",
    "Kestane Odun",
    "Çınar Odun",
    "Söğüt.Kib.Göb.Selvi Kavak",
    "Kızılağaç-Akasya",
    "Ihlamur",
    "Diş Budak",
]

URUN_KATEGORILERI = [
    "Odun / Tomruk",
    "Kağıtlık",
    "Kereste",
    "Yonga / Atık",
    "Diğer",
]

CAPLER = ["-", "6cm altı", "6-15cm arası", "15 üstü"]
BIRIMLER = ["Ton", "Ster", "m³", "Kg"]

TURKCE_AYLAR = [
    "", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]

DEFAULT_PRODUCT_SEEDS = [
    {"name": "Kayın Odun", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "2850.00", "min_stock_level": "60.0000"},
    {"name": "Çam Odun", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "2350.00", "min_stock_level": "75.0000"},
    {"name": "Çam Odun (Yanık Saha)", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "1950.00", "min_stock_level": "30.0000"},
    {"name": "Meşe Odun", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "3100.00", "min_stock_level": "50.0000"},
    {"name": "Kavak Odun", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "1850.00", "min_stock_level": "25.0000"},
    {"name": "Orman Kavağı", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "1750.00", "min_stock_level": "20.0000"},
    {"name": "Kestane Odun", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "2950.00", "min_stock_level": "20.0000"},
    {"name": "Çınar Odun", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "2100.00", "min_stock_level": "15.0000"},
    {"name": "Söğüt.Kib.Göb.Selvi Kavak", "category": "Kağıtlık", "default_unit": "Ster", "default_price": "1650.00", "min_stock_level": "25.0000"},
    {"name": "Kızılağaç-Akasya", "category": "Odun / Tomruk", "default_unit": "Ton", "default_price": "2200.00", "min_stock_level": "20.0000"},
    {"name": "Ihlamur", "category": "Kereste", "default_unit": "m³", "default_price": "4200.00", "min_stock_level": "15.0000"},
    {"name": "Diş Budak", "category": "Kereste", "default_unit": "m³", "default_price": "4800.00", "min_stock_level": "15.0000"},
]

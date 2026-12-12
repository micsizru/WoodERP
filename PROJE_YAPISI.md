# WoodERP – Proje Yapısı ve Mimari Haritası

> **Amaç:** Bu dosya, geliştiricilerin ve yapay zeka ajanlarının tüm kod tabanını taramadan *"X nerededir, Y değişince nereye dokunulur?"* sorusuna saniyeler içinde yanıt bulması için tutulur.

---

## 1. Dizin Ağacı

```text
WoodERP/
├── app.py                      # Local geliştirme giriş noktası (auto-venv + DB kontrol + Flask run)
├── wsgi.py                     # PythonAnywhere / WSGI giriş noktası (create_app() çağırır)
├── config.py                   # Config sınıfı (SECRET_KEY, SQLite URI, çerez ve CSRF ayarları)
├── requirements.txt            # Üretim bağımlılıkları (sabit sürümlü)
├── requirements-dev.txt        # Geliştirme/test bağımlılıkları (pytest)
├── pytest.ini                  # pytest ayarları (pythonpath=., testpaths=tests)
├── PROJE_YAPISI.md             # Bu dosya (Canlı mimari harita)
├── README.md                   # Kurulum, çalıştırma ve genel tanıtım
│
├── app/
│   ├── __init__.py             # create_app(): logging, Request-ID, SQLite PRAGMA, security headers, 404/500
│   ├── extensions.py           # db (SQLAlchemy + naming convention), migrate, csrf (CSRFProtect)
│   ├── exceptions.py           # DomainError, EntityNotFoundError, ValidationError
│   ├── constants.py            # AGAC_CINSLERI, CAPLER, BIRIMLER, TURKCE_AYLAR
│   ├── utils.py                # istanbul_today(), get_istanbul_time(), tarih_araligi_hesapla(), sanitize_excel_cell(), yeni_firma_kodu_uret()
│   ├── models.py               # ORM Modelleri (FirmaMixin, Cari, Fabrika, Fis, FisDetayi, MevcutStok, GelecekStok, StokBildirim)
│   │
│   ├── routes/                 # İnce HTTP katmanı (validasyon/hata yakalama + servis çağrısı + template/JSON)
│   │   ├── main.py             # /, /health, navbar bildirim sayacı (context processor)
│   │   ├── fis.py              # /yeni_fis, /fisleri_goruntule, /fis_detay, /fis_duzenle, /fis_arsivle, /fis_geri_yukle, /fis_sil, /tek_fis_*
│   │   ├── kartlar.py          # /kartlar, /kart_ekle, /kart_duzenle, /kart_sil
│   │   ├── stoklar.py          # /stoklar, /api/stok_getir, /stok_onayla, /stok_reddet, /stok_ekle_manuel, /gelecek_stok_ekle, /stok_duzenle, /stok_sil
│   │   └── raporlar.py         # /raporlar, /rapor_indir (Excel JSON), /rapor_indir_pdf (HTML fragment)
│   │
│   ├── services/               # İş mantığı ve veritabanı işlemleri (HTTP'den bağımsız)
│   │   ├── fis_service.py      # Fiş oluşturma/güncelleme, Counter değişim kontrolü, stok iade, arşivle/geri yükle/kalıcı sil
│   │   ├── stok_service.py     # Gelecek stok takibi, onay/red, uygulanan_miktar ile 0'da sabitleme, manuel stok CRUD
│   │   ├── kartlar_service.py  # Cari/Fabrika CRUD ve N+1'siz tek gruplu hacim sorgusu (get_all_hacimler)
│   │   └── report_service.py   # Rapor sorgulama, firma filtresi, LEFT JOIN + coalesce, Excel formül koruması
│   │
│   ├── static/
│   │   ├── style.css           # Tasarım sistemi tokenları (--ma-*), mobil düzen, erişilebilirlik ve rapor stilleri
│   │   ├── favicon.jpg
│   │   └── js/
│   │       └── fis_form.js     # Fiş oluşturma & düzenleme ortak JS modülü (CSRF, validasyon, dinamik satırlar)
│   │
│   └── templates/
│       ├── layouts/base.html   # Ana iskelet, skip link, navbar, flash mesajları, globalConfirm modalı
│       ├── errors/             # 400.html, 404.html, 500.html
│       ├── home/index.html     # Ana sayfa (hızlı işlemler + son 5 aktif fiş)
│       ├── fis/                # create.html, edit.html, list.html (aktif/arşiv), detail.html
│       ├── kartlar/index.html  # Cari & Fabrika kartları ve işlem hacimleri
│       ├── stok/index.html     # Bekleyen işlemler, mevcut stoklar, gelecek taahhütler
│       ├── raporlar/index.html # 3 adımlı Rapor Sorgulama Merkezi + ExcelJS / html2pdf.js istemci üretimi
│       └── pdf/                # fis_pdf.html, rapor_pdf.html (client-side PDF şablon parçaları)
│
├── migrations/                 # Alembic / Flask-Migrate şema geçmişi
├── scripts/
│   └── seed_demo.py            # Gerçekçi Anadolu kooperatif/fabrika demo verisi üretici
├── tests/                      # pytest otomatik test paketi
│   ├── conftest.py
│   ├── test_stok_integrity.py
│   ├── test_fis_lifecycle.py
│   ├── test_kartlar_and_utils.py
│   └── test_routes_and_security.py
└── _arsiv/                     # (.gitignore'da) Eski veritabanı/rapor yedekleri
```

---

## 2. "X Değiştirmek İçin Nereye Bakmalı?" Hızlı Başvuru

| İhtiyaç / Değişiklik | Doğrudan Gidilecek Dosya(lar) |
|---|---|
| Yeni ağaç cinsi, çap veya birim eklemek | `app/constants.py` |
| Fiş oluşturma / düzenleme / arşivleme / kalıcı silme iş mantığı | `app/services/fis_service.py` + `app/routes/fis.py` |
| Fiş formu arayüzü veya satır ekleme/stok rozeti davranışı | `app/templates/fis/create.html`, `edit.html`, `app/static/js/fis_form.js` |
| Stok onay/red, 0'da sabitleme veya gelecek stok teslim mantığı | `app/services/stok_service.py` + `app/routes/stoklar.py` |
| Cari / Fabrika kartları veya ticaret hacmi hesaplama | `app/services/kartlar_service.py` + `app/routes/kartlar.py` |
| Rapor tarih aralıkları, filtreler veya Excel/PDF çıktısı | `app/utils.py` (`tarih_araligi_hesapla`) + `app/services/report_service.py` + `app/templates/raporlar/index.html` |
| Veritabanı tablo veya kolon değişikliği | `app/models.py` -> ardından `flask --app wsgi:app db migrate` & `upgrade` |
| Renkler, tema tokenları, mobil kırılımlar, kontrast | `app/static/style.css` + `app/templates/layouts/base.html` |
| Güvenlik başlıkları, SQLite PRAGMA, loglama, 404/500 | `app/__init__.py` + `config.py` |
| Otomatik test eklemek | `tests/` altında ilgili test dosyası -> `.\venv\Scripts\pytest.exe -v` |

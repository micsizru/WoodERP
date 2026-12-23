# WoodERP – Proje Yapısı ve Mimari Haritası

> **Amaç:** Kod tabanını taramadan *"X nerededir, Y fonksiyonu ne iş yapar, Z değişince nereye dokunulur?"* sorusuna hızlı yanıt verir.

---

## 1. Dizin Ağacı

```text
WoodERP/
├── app.py                      # Yerel geliştirme giriş noktası (auto-venv + DB/tohum init + Flask run)
├── wsgi.py                     # PythonAnywhere / WSGI giriş noktası
├── config.py                   # Ortam ve güvenlik ayarları (SECRET_KEY, SQLite, BACKUP_DIR, ITEMS_PER_PAGE, MAX_CONTENT_LENGTH, SEND_FILE_MAX_AGE_DEFAULT)
├── .env.example                # Örnek ortam değişkenleri şablonu
├── requirements.txt            # Üretim bağımlılıkları
├── requirements-dev.txt        # Test bağımlılıkları (pytest)
├── pytest.ini                  # pytest ayarları
├── PROJE_YAPISI.md             # Bu dosya (canlı dosya/fonksiyon haritası)
├── README.md                   # Kurulum ve genel tanıtım
│
├── app/
│   ├── __init__.py             # create_app(): logging, Request-ID, SQLite PRAGMA (FK+busy_timeout+WAL), 404/413/500
│   ├── extensions.py           # db (naming convention), migrate, csrf
│   ├── security_context.py     # get_current_actor() ('admin'; ileride login buradan bağlanır)
│   ├── exceptions.py           # DomainError, EntityNotFoundError, ValidationError, DuplicateReceiptError
│   ├── constants.py            # Varsayılan malzeme/çap/birim tohumları ve ürün kategorileri
│   ├── utils.py                # istanbul_today(), get_istanbul_naive(), to_decimal(), round_money(), round_qty(), tarih_araligi_hesapla(), sanitize_excel_cell(), sanitize_filename()
│   ├── models.py               # 12 tablo (TimestampMixin, AuditMixin, DocumentSequence, Partner, Product, DimensionOption, Fis, FisDetayi, MevcutStok, GelecekStok, StokBildirim, StockLedgerEntry, AuditLog, SystemNotification)
│   │
│   ├── i18n/                   # TR / RU JSON sözlükleri (t, t_domain, get_months, get_js_translations)
│   │   ├── __init__.py
│   │   ├── tr.json             # Türkçe arayüz + multi-paragraph help.* tooltip metinleri
│   │   └── ru.json             # Rusça arayüz + multi-paragraph help.* tooltip metinleri
│   │
│   ├── routes/                 # İnce HTTP katmanı (7 Blueprint)
│   │   ├── main.py             # /, /health, /set-lang/<lang>, /api/quick_search (Partner→Product→Fiş), /bildirim/okundu/<id>, /bildirim/tumunu_okundu
│   │   ├── fis.py              # /yeni_fis (?kopya=), /fisleri_goruntule, /fis_detay, /fis_duzenle, /fis_arsivle, /fis_geri_yukle, /fis_sil, /fis_toplu_islem, /api/fisler_secili_excel, /api/fis_no_kontrol, /tek_fis_excel, /tek_fis_pdf
│   │   ├── kartlar.py          # /kartlar (arama/arşiv), /kart/<kod> (detay), /kart_ekle, /kart_duzenle, /kart_sil, /kart_geri_yukle, /api/import/kartlar
│   │   ├── stoklar.py          # /stoklar (bekleyen/mevcut/gelecek), /stok_hareketleri (ayrı sayfa), /stok_toplu_islem, /api/stok_getir, /api/mevcut_stok_excel, /api/stok_hareket_excel, /api/import/stok, /stok_onayla, /stok_reddet, CRUD
│   │   ├── raporlar.py         # /raporlar (get_builder_context), /api/rapor_ozet (canlı SQL özet), /rapor_indir, /rapor_indir_pdf
│   │   ├── analiz.py           # /analiz (ABC + Stok Yeterliliği), /api/analiz/abc
│   │   └── sistem.py           # /sistem (audit/anaveri/seriler/yedek), ürün/seçenek CRUD, /sistem/yedek/olustur, /indir, /json, /yukle (.db/.json), /indir_kayitli, /yukle_kayitli, /sil_kayitli
│   │
│   ├── services/               # HTTP'den bağımsız iş mantığı katmanı
│   │   ├── sequence_service.py     # SequenceService: next_code(), get_or_create(), ensure_core_sequences(), list_sequences()
│   │   ├── audit_service.py        # AuditService: log(), query_logs(), recent_for_entity(), get_module/action_label(), format_changes_for_humans()
│   │   ├── backup_service.py       # BackupService: get_database_health(), get_last_backup_info(), save_sqlite_backup_to_disk(), create_sqlite_backup_bytes(), create_json_export_payload(), restore_any_backup(), restore_json_backup(), restore_sqlite_backup(), kayıtlı yedek indir/dön/sil, prune_old_backups()
│   │   ├── fis_service.py          # FisService: create_fis(), update_fis(), archive_fis(), restore_fis(), delete_fis(), bulk_archive_or_restore(), stoklari_geri_al(), find_duplicate_receipt_no() (+409 DuplicateReceiptError), list_fis_paginated()
│   │   ├── kartlar_service.py      # KartlarService: list_partners(), get_all_hacimler() (N+1'siz), get_partner_detail(), CRUD / restore, bulk_import_partners()
│   │   ├── master_data_service.py  # MasterDataService: ensure_defaults(), product & option CRUD / archive / restore
│   │   ├── notification_service.py # NotificationService: sync_system_notifications() (birim duyarlı SQL + yedek hatırlatma), get_header_bundle(), get_header_payload(), push(), mark_read(), mark_all_read()
│   │   ├── report_service.py       # ReportService: build_filter_spec(), get_builder_context(), get_report_view(), get_summary_payload(), get_excel_payload(), get_pdf_context()
│   │   ├── sequence_service.py     # SequenceService: next_code(), get_or_create(), ensure_core_sequences(), list_sequences()
│   │   ├── stok_service.py         # StokService: process_future_stocks(), approve/reject_notification(), bulk_process_notifications(), bulk_import_stock(), record_ledger(), query_ledger(), query_processed_notifications()
│   │   └── analytics_service.py    # AnalyticsService: get_dashboard_summary(), get_abc_analysis() (N+1'siz), get_inventory_health() (birim duyarlı), get_monthly_trend()
│   │
│   ├── static/
│   │   ├── style.css           # Orman yeşili tasarım sistemi, sidebar/topbar, .erp-action-bar, .table-mobile-cards, @media print, .rb-* rapor oluşturucu, .qs-ms çipler, .erp-help-popover, .erp-notif-menu
│   │   └── js/
│   │       ├── exports.js      # Ortak tarayıcı taraflı ExcelJS / html2pdf.js dışa & içe aktarma (toast bildirimli)
│   │       ├── fis_form.js     # Fiş oluşturma/düzenleme/kopyalama (canlı toplam, 409 mükerrer onayı, onaylı düzenleme uyarısı, placeholder fiyat yok)
│   │       └── raporlar.js     # İki sütunlu rapor oluşturucu, çoklu seçim çipleri, canlı /api/rapor_ozet yenileme ve Excel/PDF export (500+ satır uyarısı)
│   │
│   └── templates/
│       ├── layouts/base.html   # Sidebar + Topbar + Ctrl+K Quick Search + Genel Bildirim Dropdown + Popover init + globalConfirm
│       ├── home/index.html     # Ana Panel (KPI, 6 aylık trend, kritik stok, top ürünler/cariler, son fişler, son işlemler)
│       ├── fis/                # create.html, edit.html, list.html (arama/filtre/sayfalama), detail.html (indirme + geçmiş)
│       ├── kartlar/            # index.html (arama/arşiv/geri yükleme), detail.html
│       ├── stok/
│       │   ├── index.html      # Bekleyen (toplu onay/red + #islenen-kayitlar linki), Mevcut (Excel indirme/yükleme), Gelecek
│       │   └── hareketler.html # Bağımsız Stok Hareketleri ve İşlenmiş Onay/Red Kayıtları sayfası (/stok_hareketleri)
│       ├── analiz/index.html   # ABC Dağılımı + Stok Yeterliliği (? bilgi tooltip'li)
│       ├── raporlar/index.html # İki sütunlu Rapor Oluşturucu (açık kriterler + canlı Rapor Çıktısı kartı + örnek önizleme modalı)
│       ├── sistem/index.html   # İşlem Kayıtları, Tanımlar, Numara Serileri, Yedekleme (? bilgi tooltip'li)
│       ├── pdf/                # fis_pdf.html, rapor_pdf.html
│       └── errors/             # 400.html, 404.html, 500.html
│
├── migrations/versions/        # Alembic şema geçmişi (65f16623ce1b → 2576e760d322)
├── scripts/
│   ├── seed_demo.py            # 6 aylık gerçekçi demo veri üretici
│   └── auto_backup.py          # PythonAnywhere Tasks için günlük otomatik yedek & eski yedek temizleme scripti
├── tests/                      # 36 pytest testi (0 hata, 0 uyarı)
├── backups/                    # (.gitignore) Geri yükleme öncesi otomatik güvenlik yedekleri
└── .deprecated_monolith/       # (.gitignore) Eski/kullanılmayan dosyaların süpürüldüğü arşiv
```

---

## 2. "X Değiştirmek İçin Nereye Bakmalı?"

| İhtiyaç | Dosya(lar) |
|---|---|
| Üst bar genel bildirim kuralları veya yeni bildirim kaynağı eklemek | `app/services/notification_service.py` + `app/routes/main.py` |
| Hızlı arama (`Ctrl+K`) sıralaması, limitleri veya ikon/renkleri | `app/routes/main.py` (`quick_search`) + `app/templates/layouts/base.html` |
| Gelecekte login eklerken aktif kullanıcıyı bağlamak | `app/security_context.py` (`get_current_actor`) |
| Yeni numara serisi (ör. `SIP-2026-`) | `app/services/sequence_service.py` |
| ABC (Pareto) veya Stok Yeterliliği (`× 1.35`, `14 gün`) eşikleri | `app/services/analytics_service.py` |
| Yedekleme / bütünlük / restore kuralları | `app/services/backup_service.py` |
| Rapor filtreleri, canlı özet veya Excel/PDF kolonları | `app/services/report_service.py`, `app/templates/raporlar/index.html`, `app/static/js/raporlar.js` |
| Malzeme, çap veya ölçü birimi eklemek | Arayüzde `/sistem?tab=anaveri` (tohumlar: `app/constants.py`) |
| Excel dışa/içe aktarma ve şablon indirme | `app/static/js/exports.js`, `app/routes/stoklar.py`, `app/routes/kartlar.py`, `app/routes/fis.py` |
| Stok Hareketleri sayfası ve işlenmiş onay/red geçmişi | `app/templates/stok/hareketler.html`, `app/routes/stoklar.py` (`/stok_hareketleri`) |
| TR / RU metinler ve `?` bilgi tooltip'leri | `app/i18n/tr.json` ve `app/i18n/ru.json` |

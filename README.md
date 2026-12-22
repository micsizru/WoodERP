# 🌲 WoodERP – Orman Ürünleri Sevkiyat, Stok ve Analiz Sistemi

**WoodERP**, PythonAnywhere ücretsiz plan (**1 senkron WSGI worker + SQLite**) kısıtlarına sadık kalarak geliştirilmiş modüler bir sevkiyat, stok ve anaveri yönetim uygulamasıdır.

> **Kapsam Notu:** Finansal bakiye/cari ödeme takibi ve kullanıcı giriş ekranı bilinçli olarak kapsam dışındadır. İşlem hacmi (₺) ve miktar takibi yapılır; tüm işlem geçmişinde aktif kullanıcı `app/security_context.py::get_current_actor()` üzerinden şimdilik `"admin"` olarak kaydedilir.

---

## ✨ Özellikler

- **Yönetim Paneli (`/`):** Aylık hacim & % değişim, sevkiyat sayısı, bekleyen onay, stok uyarıları, 6 aylık trend grafiği (CDN bağımsız), birim bazlı özet, en çok sevk edilen ürünler/cariler, son fişler ve son işlemler.
- **Normalize Veritabanı (12 Tablo):**
  - `business_partner` (`Partner`): Birleşik cari/fabrika kartı (değişmez benzersiz `firma_kodu`).
  - `product` & `dimension_option`: Arayüzden yönetilebilen malzeme kartları (varsayılan birim, ref. fiyat, kritik stok eşiği), çap ve ölçü birimleri (`/sistem?tab=anaveri`).
  - `document_sequence`: Monotonik numara serileri (`C-`, `F-`, `MAT-`, `SVK-YYYY-`, `MOV-YYYY-`). Silinen/arşivlenen kayıtların kodları asla yeniden verilmez.
  - `fis` & `fis_detayi`: `Decimal/Numeric` hassasiyetli sevkiyat fişleri, not alanı, mükerrer fiş no uyarısı, sunucu taraflı arama/filtre/sayfalama.
  - `mevcut_stok`, `gelecek_stok`, `stok_bildirim`: 0'da sabitleme & hayalet stok koruması, işlenmiş bildirim geçmişi.
  - `stock_ledger`: Değiştirilemez stok hareket kaydı (`Önceki → Değişim → Sonraki`).
  - `audit_log`: Tüm kritik işlemlerin tarihçe ve değişiklik farkları.
  - `system_notification`: Stok onay kuyruğundan bağımsız üst bar genel bildirim merkezi (`199` bekleyen stok işlemi = `1` özet bildirim, okundu takibi).
- **Analizler (`/analiz`):** Ürün / Cari / Fabrika boyutlarında ABC (Pareto 80/15/5) dağılımı, Excel çıktısı ve son 30 günlük çıkış hızına göre **Stok Yeterliliği (kalan gün)** görünümü.
- **Raporlar (`/raporlar`):** İki sütunlu rapor oluşturucu (açık dönem butonları, çoklu seçim çipli cari/fabrika/ürün/çap/birim filtreleri, yıl sınırı yok), canlı `Rapor Çıktısı` özet kartı, isteğe bağlı ilk 5 satır önizleme ve Excel/PDF üretimi.
- **Sistem Ayarları (`/sistem`):** İşlem Kayıtları, Tanımlar, Numara Serileri ve **Yedekleme** (SQLite Hot Online Backup `.db`, SHA-256 doğrulamalı JSON dışa aktarım, otomatik güvenlik yedekli geri yükleme).
- **Hızlı Arama (`Ctrl+K`):** `Partner → Product → Fiş` sıralı, kategori renk/ikon ayrımlı arama paleti.
- **Çoklu Dil (TR / RU):** Tüm arayüz, doğrulama mesajları, PDF/Excel çıktıları ve `?` bilgi tooltip'leri Türkçe ve Rusça uyumludur.

Detaylı dosya/fonksiyon haritası: **[PROJE_YAPISI.md](PROJE_YAPISI.md)** · Mimari kararlar: **[.agents/KARAR_GECMISI.md](.agents/KARAR_GECMISI.md)**

---

## 🚀 Kurulum ve Çalıştırma

```bash
python -m venv venv
venv\Scripts\activate          # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt

flask --app wsgi:app db upgrade
python scripts/seed_demo.py    # 6 aylık gerçekçi demo veri
python app.py                  # veya Windows'ta: calistir.bat
```

## 🧪 Otomatik Testler

```bash
pip install -r requirements-dev.txt
pytest -v                      # 31 passed (0 hata, 0 uyarı)
```

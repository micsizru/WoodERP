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
  - `fis` & `fis_detayi`: `Decimal/Numeric` hassasiyetli sevkiyat fişleri, not alanı, kopyala (`?kopya=<id>`), canlı toplam barı, yazdırmada iç kod gizleme, sunucu onaylı mükerrer fiş no kontrolü (`HTTP 409`), onaylı fiş düzenleme uyarısı, toplu arşiv/geri yükleme/Excel.
  - `mevcut_stok`, `gelecek_stok`, `stok_bildirim`: 0'da sabitleme & hayalet stok koruması, **birim duyarlı** kritik stok eşiği, toplu onay/red/tümünü onayla (`/stoklar` sade 3 sekme: `Bekleyen`, `Mevcut`, `Gelecek`), Excel'den toplu stok ve kart yükleme.
  - `stock_ledger`: Değiştirilemez stok hareket defteri (`/stok_hareketleri` — `Stoklar` sayfasından tamamen bağımsız sayfa; işlenmiş onay/red geçmişi `#islenen-kayitlar` çapası ve Excel çıktısı).
  - `audit_log`: Tüm kritik işlemlerin tarihçesi ve okunabilir (ham JSON içermeyen) değişiklik tablosu.
  - `system_notification`: Stok onay kuyruğundan bağımsız üst bar genel bildirim merkezi (`199` bekleyen stok işlemi = `1` özet bildirim, yedekleme hatırlatması, okundu takibi).
- **Analizler (`/analiz`):** Ürün / Cari / Fabrika boyutlarında ABC (Pareto 80/15/5) dağılımı, Excel çıktısı ve son 30 günlük çıkış hızına göre **Stok Yeterliliği (kalan gün)** görünümü.
- **Raporlar (`/raporlar`):** İki sütunlu rapor oluşturucu (açık dönem butonları, çoklu seçim çipli cari/fabrika/ürün/çap/birim filtreleri, yıl sınırı yok), canlı `Rapor Çıktısı` özet kartı, isteğe bağlı ilk 5 satır önizleme ve Excel/PDF üretimi.
- **Sistem Ayarları (`/sistem`):** Sade Türkçe/Rusça İşlem Kayıtları, Tanımlar, Numara Serileri ve **Yedekleme** (`backups/` klasörüne tek tık kayıt, bilgisayara indirme, birleşik `.db`/`.json` SHA-256 doğrulamalı geri yükleme, kayıtlı yedekten indir/dön/sil, günlük otomatik yedek scripti ve 7+ gün hatırlatma).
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
pytest -v
```

## ☁️ PythonAnywhere Kurulum & Günlük Otomatik Yedek

1. `.env.example` dosyasını referans alıp PythonAnywhere WSGI dosyanızda en az şu ortam değişkenlerini tanımlayın:
   - `SECRET_KEY`: Uzun, rastgele bir anahtar (`python -c "import secrets; print(secrets.token_hex(32))"`)
   - `SESSION_COOKIE_SECURE=1`
2. İlk kurulumda `flask --app wsgi:app db upgrade` komutunu çalıştırın.
3. **Tasks** sekmesinden günde 1 kez çalışacak otomatik yedek görevini ekleyin (varsayılan olarak son 14 otomatik yedeği saklar, diski şişirmez):
   ```bash
   /home/KULLANICI/WoodERP/venv/bin/python /home/KULLANICI/WoodERP/scripts/auto_backup.py --keep 14
   ```

# 🌲 WoodERP

**Orman ürünleri ticareti yapan işletmeler için modern sevkiyat, stok ve analiz yönetim sistemi.**

WoodERP; günlük fiş kesiminden stok onay süreçlerine, müşteri/fabrika kartlarından ABC analizlerine ve tek tıkla Excel/PDF raporlamaya kadar tüm operasyonu tek bir sade arayüzde toplar.

![WoodERP Yönetim Paneli](docs/screenshots/dashboard.png)

*Yukarıdaki ekran görüntüsünde yer alan firma, ürün, fiyat ve sevkiyat kayıtları **demo (temsili)** verilerdir.*

---

## ✨ Neler Sunuyor?

- **Yönetim Paneli**
  Aylık işlem hacmi, bir önceki aya göre değişim, sevkiyat sayısı, bekleyen onaylar ve kritik stok uyarıları tek ekranda. Son 6 aylık trend grafiği, birim bazlı özetler ve en çok hareket gören ürün/carilerle işletmenin nabzı her an elinizin altında.

- **Sevkiyat ve Fiş Yönetimi**
  Fişleri hızlıca oluşturun, kopyalayın, düzenleyin, arşivleyin veya yazdırın. Canlı toplam hesaplama, mükerrer fiş numarası uyarısı ve tek tıkla Excel/PDF çıktısı ile hataları en aza indirir.

- **Stok ve Onay Takibi**
  Depodaki mevcut stoğu ve gelecek (bekleyen) girişleri ayrı ayrı yönetin. Bekleyen işlemleri tek tek veya topluca onaylayın/reddedin. Kritik stok eşikleri ölçü birimine göre hesaplanır ve bağımsız **Stok Hareketleri** ekranından tüm geçmiş izlenebilir.

- **Cari, Fabrika ve Ürün Kartları**
  Müşteri, tedarikçi, fabrika ve ürün tanımlarını tek merkezde düzenli tutun. Excel şablonlarıyla toplu kart ve stok yükleyerek veri girişini hızlandırın.

- **Analizler ve Stok Yeterliliği**
  Ürün, cari ve fabrika bazında **ABC (Pareto)** dağılımıyla işinizin asıl lokomotiflerini görün. Son 30 günlük çıkış hızına göre hangi ürünün yaklaşık kaç gün yeteceğini önceden takip edin.

- **Esnek Rapor Oluşturucu**
  Dönem, cari, fabrika, ürün, çap, ölçü birimi ve tutar aralığına göre filtreleyin; canlı özet kartında sonucu anında görüp dilediğiniz an **Excel** veya **PDF** olarak dışa aktarın.

- **Yedekleme ve Güvenilirlik**
  Tek tıkla diske veya bilgisayarınıza yedek alın, gerektiğinde eski bir yedeğe doğrulamalı şekilde geri dönün. Sistem düzenli yedek almayı unutmamanız için otomatik hatırlatma da üretir.

- **Günlük Kullanım Kolaylığı**
  - **`Ctrl + K` Hızlı Arama:** Cari, ürün veya fişe saniyeler içinde ulaşın.
  - **Türkçe & Rusça (TR / RU):** Tüm arayüz, bildirimler ve çıktılar iki dilde çalışır.
  - **Mobil & Yazdırma Uyumu:** Daraltılabilir yan menü, telefona uyumlu tablolar ve temiz yazdırma çıktıları.
  - **Bildirim Merkezi & İşlem Geçmişi:** Kritik uyarıları üst bardan takip edin; yapılan tüm değişiklikleri sade ve okunabilir bir geçmiş tablosunda inceleyin.

---

## 🛠️ Kurulum ve Çalıştırma

```bash
python -m venv venv
venv\Scripts\activate          # Linux / macOS: source venv/bin/activate
pip install -r requirements.txt

flask --app wsgi:app db upgrade
python scripts/seed_demo.py    # Opsiyonel: 6 aylık demo veri yükler
python app.py                  # veya Windows'ta: calistir.bat
```

### Otomatik Testler

```bash
pip install -r requirements-dev.txt
pytest -v
```

---

## ⚙️ Teknik Detaylar

- **Mimari:** Flask Blueprint tabanlı katmanlı yapı (`routes` ince HTTP katmanı, `services` iş mantığı katmanı, `models` veri katmanı).
- **Veritabanı & Şema:** SQLite (WAL modu + foreign key koruması) ve Flask-Migrate (Alembic). 12 uygulama tablosu ile normalize edilmiş veri modeli (`business_partner`, `product`, `dimension_option`, `document_sequence`, `fis`, `fis_detayi`, `mevcut_stok`, `gelecek_stok`, `stok_bildirim`, `stock_ledger`, `audit_log`, `system_notification`).
- **Hassasiyet & Bütünlük:** Parasal ve miktarsal hesaplamalarda `Decimal/Numeric` kullanımı, monotonik numara serileri, değiştirilemez stok hareket defteri (`stock_ledger`), `SHA-256` doğrulamalı `.db`/`.json` yedek geri yükleme ve mükerrer fiş kontrolü (`HTTP 409`).
- **Ön Yüz & Çıktılar:** Sunucu taraflı şablonlar, CDN bağımsız trend grafikleri, tarayıcı taraflı Excel/PDF üretimi ve JSON tabanlı TR/RU yerelleştirme (`app/i18n/`).
- **Yayın Ortamı:** PythonAnywhere ücretsiz plan (**1 senkron WSGI worker + SQLite**) kısıtlarına uygun olarak tasarlanmıştır.
  - `.env.example` dosyasını referans alıp WSGI ortamında en az `SECRET_KEY` ve `SESSION_COOKIE_SECURE=1` değişkenlerini tanımlayın.
  - Günlük otomatik yedek için **Tasks** sekmesine aşağıdaki komutu ekleyin:
    ```bash
    /home/KULLANICI/WoodERP/venv/bin/python /home/KULLANICI/WoodERP/scripts/auto_backup.py --keep 14
    ```
- **Proje Kapsamı:** Finansal bakiye/cari ödeme takibi ve kullanıcı giriş ekranı bilinçli olarak kapsam dışındadır. Aktif işlem kullanıcısı ileride genişletilebilir şekilde `app/security_context.py::get_current_actor()` üzerinden yönetilir.

Detaylı dosya ve modül haritası için **[PROJE_YAPISI.md](PROJE_YAPISI.md)** dosyasına bakabilirsiniz.

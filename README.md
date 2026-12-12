# 🌲 WoodERP - Akıllı Kereste ve Sevkiyat Takip Sistemi

## 🇹🇷 WoodERP Nedir?
Geleneksel kereste ticaretinde stok takibi, fiş kayıtları ve cari/fabrika bilgileri genellikle kağıt-kalem veya karmaşık defterler üzerinden yürütülür. **WoodERP**, bu süreçleri dijitalleştirerek sevkiyat fişlerini, kooperatif ve fabrika cari kartlarını, anlık/gelecek stok onaylarını ve Excel/PDF raporlamayı tek bir merkezde toplar.

## 🇷🇺 Что такое WoodERP?
**WoodERP** полностью цифровизирует учет древесины, регистрацию квитанций, управление карточками контрагентов, контроль текущих и будущих остатков и формирование отчетов в Excel/PDF на базе единой модульной веб-системы.

---

## 🏗️ Teknik Mimari ve Katmanlar
Bu proje, **PythonAnywhere (1 WSGI worker)** kısıtları gözetilerek **Flask Application Factory + Blueprint + Service Layer** mimarisiyle geliştirilmiştir:

- **`app/__init__.py` (`create_app`):** Konfigürasyon, `SQLAlchemy` / `Flask-Migrate` / `CSRFProtect`, SQLite `PRAGMA foreign_keys=ON` & `WAL`, istek izleme (`X-Request-ID`), güvenlik başlıkları ve `404`/`500` hata sayfalarını bağlar.
- **`app/routes/`:** İnce HTTP katmanı (`main`, `fis`, `kartlar`, `stoklar`, `raporlar`).
- **`app/services/`:** HTTP'den bağımsız iş mantığı (`fis_service.py`, `stok_service.py`, `kartlar_service.py`, `report_service.py`).
- **`app/models.py`:** `FirmaMixin`, `Cari`, `Fabrika`, `Fis` (arşivleme destekli), `FisDetayi`, `MevcutStok`, `GelecekStok`, `StokBildirim`.
- **İstemci Tarafı Export:** Sunucu worker'ını kilitlememek için Excel (`ExcelJS`) ve PDF (`html2pdf.js`) üretimi tarayıcıda yapılır.

Detaylı dosya ve sorumluluk haritası için: **[PROJE_YAPISI.md](PROJE_YAPISI.md)**

---

## 🚀 Kurulum ve Çalıştırma

### 1. Sanal Ortam ve Bağımlılıklar
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux / Mac:
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Veritabanı Migrasyonu ve Örnek (Demo) Veri
```bash
flask --app wsgi:app db upgrade
python scripts/seed_demo.py   # İsteğe bağlı: gerçekçi örnek kooperatif/fabrika/fiş verisi yükler
```

### 3. Uygulamayı Başlatma
```bash
python app.py
# veya Windows'ta tek tıkla: calistir.bat
```
Tarayıcıdan `http://127.0.0.1:5000` adresini açın. (Üretimde WSGI giriş noktası `wsgi.py` dosyasıdır.)

---

## 🧪 Otomatik Testler
Geliştirme bağımlılıklarını yükleyip test paketini çalıştırın:
```bash
pip install -r requirements-dev.txt
pytest -v
```

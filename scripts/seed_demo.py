r"""
WoodERP Demo Veri Üretici
Kullanım: .\venv\Scripts\python.exe scripts/seed_demo.py
Mevcut tabloları temizleyip gerçekçi Anadolu orman ürünleri demo verisiyle doldurur.
r"""
from datetime import timedelta
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import create_app
from app.extensions import db
from app.models import Cari, Fabrika, Fis, FisDetayi, GelecekStok, MevcutStok, StokBildirim
from app.utils import istanbul_today


def seed():
    app = create_app()
    with app.app_context():
        bugun = istanbul_today()

        # Temiz başlangıç
        StokBildirim.query.delete()
        FisDetayi.query.delete()
        Fis.query.delete()
        GelecekStok.query.delete()
        MevcutStok.query.delete()
        Cari.query.delete()
        Fabrika.query.delete()
        db.session.commit()

        cariler = [
            Cari(
                firma_kodu="C-001",
                firma_adi="Yenice Orman Kooperatifi",
                vergi_dairesi="Yenice",
                vergi_numarasi="9140238172",
                firma_adres="Atatürk Cad. Orman İşletme Karşısı No:14, Yenice / Karabük",
                e_posta="info@yeniceormankoop.org.tr",
                telefon_no="0370 766 12 40",
                aktif_mi=True,
            ),
            Cari(
                firma_kodu="C-002",
                firma_adi="Bolu Aladağ Orman Ürünleri Koop.",
                vergi_dairesi="Bolu",
                vergi_numarasi="1780452910",
                firma_adres="Aladağ Mevkii Depo Sahası No:4, Merkez / Bolu",
                e_posta="sevkiyat@bolualadagkoop.com",
                telefon_no="0374 215 48 90",
                aktif_mi=True,
            ),
            Cari(
                firma_kodu="C-003",
                firma_adi="Dursunbey Çamlıca Kooperatifi",
                vergi_dairesi="Dursunbey",
                vergi_numarasi="3210894412",
                firma_adres="İstasyon Mah. Keresteciler Sitesi B Blok No:9, Dursunbey / Balıkesir",
                e_posta="iletisim@camlicakoop.org",
                telefon_no="0266 662 33 18",
                aktif_mi=True,
            ),
            Cari(
                firma_kodu="C-004",
                firma_adi="Kastamonu Küre Orman Kooperatifi",
                vergi_dairesi="Küre",
                vergi_numarasi="5820193746",
                firma_adres="Küre Yolu 3. Km Depo Alanı, Küre / Kastamonu",
                e_posta="muhasebe@kureorman.com",
                telefon_no="0366 751 20 75",
                aktif_mi=True,
            ),
        ]

        fabrikalar = [
            Fabrika(
                firma_kodu="F-001",
                firma_adi="Kronospan Kastamonu Entegre A.Ş.",
                vergi_dairesi="Kastamonu",
                vergi_numarasi="6080112233",
                firma_adres="Organize Sanayi Bölgesi 2. Cadde No:18, Kastamonu",
                e_posta="kabul@kronospan-demo.com",
                telefon_no="0366 214 90 00",
                aktif_mi=True,
            ),
            Fabrika(
                firma_kodu="F-002",
                firma_adi="Yıldız Entegre Kocaeli Tesisi",
                vergi_dairesi="Alemdar",
                vergi_numarasi="9480334455",
                firma_adres="Arslanbey OSB 4. Sokak No:7, Kartepe / Kocaeli",
                e_posta="hammadde@yildiz-demo.com",
                telefon_no="0262 351 40 20",
                aktif_mi=True,
            ),
            Fabrika(
                firma_kodu="F-003",
                firma_adi="Çamsan Ordu Ağaç Sanayi",
                vergi_dairesi="Ordu",
                vergi_numarasi="2410778899",
                firma_adres="Uzunisa Köyü Mevkii, Altınordu / Ordu",
                e_posta="satinalma@camsan-demo.com",
                telefon_no="0452 225 61 10",
                aktif_mi=True,
            ),
            Fabrika(
                firma_kodu="F-004",
                firma_adi="Bandırma Kontrplak ve Kereste A.Ş.",
                vergi_dairesi="Bandırma",
                vergi_numarasi="1400556677",
                firma_adres="Bursa Asfaltı 8. Km Sanayi Bölgesi, Bandırma / Balıkesir",
                e_posta="lojistik@bandirmakereste.com",
                telefon_no="0266 718 55 30",
                aktif_mi=True,
            ),
        ]

        db.session.add_all(cariler + fabrikalar)
        db.session.flush()

        mevcut_stoklar = [
            MevcutStok(cari_kodu="C-001", kalem="Kayın Odun", miktar=142.5, birim="Ton"),
            MevcutStok(cari_kodu="C-001", kalem="Çam Tomruk", miktar=86.0, birim="m³"),
            MevcutStok(cari_kodu="C-002", kalem="Çam Odun", miktar=210.0, birim="Ton"),
            MevcutStok(cari_kodu="C-002", kalem="Göknar Tomruk", miktar=64.25, birim="m³"),
            MevcutStok(cari_kodu="C-003", kalem="Karaçam Kağıtlık", miktar=175.0, birim="Ster"),
            MevcutStok(cari_kodu="C-004", kalem="Meşe Odun", miktar=94.0, birim="Ton"),
        ]
        db.session.add_all(mevcut_stoklar)

        gelecek_stoklar = [
            GelecekStok(
                cari_kodu="C-001",
                kalem="Kayın Odun",
                miktar=45.0,
                birim="Ton",
                teslim_tarihi=bugun - timedelta(days=10),
                durum="teslim_alindi",
            ),
            GelecekStok(
                cari_kodu="C-002",
                kalem="Çam Odun",
                miktar=60.0,
                birim="Ton",
                teslim_tarihi=bugun,
                durum="bekliyor",
            ),
            GelecekStok(
                cari_kodu="C-003",
                kalem="Karaçam Kağıtlık",
                miktar=80.0,
                birim="Ster",
                teslim_tarihi=bugun + timedelta(days=5),
                durum="bekliyor",
            ),
            GelecekStok(
                cari_kodu="C-004",
                kalem="Meşe Odun",
                miktar=55.0,
                birim="Ton",
                teslim_tarihi=bugun + timedelta(days=12),
                durum="bekliyor",
            ),
        ]
        db.session.add_all(gelecek_stoklar)
        db.session.flush()

        # Onaylanmış geçmiş gelecek stok bildirimi
        db.session.add(
            StokBildirim(
                tip="ekleme",
                cari_kodu="C-001",
                kalem="Kayın Odun",
                islem_miktari=45.0,
                uygulanan_miktar=45.0,
                birim="Ton",
                durum="onaylandi",
                gelecek_stok_id=gelecek_stoklar[0].id,
            )
        )

        ornek_fisler = [
            (0, "C-001", "F-001", "78 YN 412", "KRN-2026-881", True, "bekliyor", [
                ("Kayın Odun", "15 üstü", 24.5, "Ton", 2850.0, False),
                ("Çam Tomruk", "25 üstü", 12.0, "m³", 5400.0, False),
            ]),
            (1, "C-002", "F-002", "14 AB 709", "YLD-2026-410", True, "bekliyor", [
                ("Çam Odun", "6-15cm arası", 26.2, "Ton", 2350.0, False),
            ]),
            (2, "C-003", "F-004", "10 DR 554", "BND-2026-192", True, "onaylandi", [
                ("Karaçam Kağıtlık", "6-15cm arası", 34.0, "Ster", 1950.0, False),
            ]),
            (4, "C-004", "F-001", "37 KR 218", "KRN-2026-845", True, "onaylandi", [
                ("Meşe Odun", "15 üstü", 22.8, "Ton", 3100.0, False),
                ("Kayın Yonga", "İnce", 15.0, "Ton", 1650.0, True),
            ]),
            (7, "C-001", "F-002", "78 YN 108", "YLD-2026-392", True, "onaylandi", [
                ("Kayın Odun", "15 üstü", 25.0, "Ton", 2800.0, False),
            ]),
            (11, "C-002", "F-003", "14 BL 882", "CMS-2026-118", True, "onaylandi", [
                ("Göknar Tomruk", "25 üstü", 18.5, "m³", 5100.0, False),
            ]),
            (16, "C-003", "F-004", "10 DR 301", "BND-2026-160", True, "onaylandi", [
                ("Karaçam Kağıtlık", "6-15cm arası", 40.0, "Ster", 1900.0, False),
            ]),
            (23, "C-001", "F-001", "78 YN 412", "KRN-2026-790", True, "onaylandi", [
                ("Kayın Odun", "15 üstü", 27.4, "Ton", 2750.0, False),
            ]),
            (35, "C-004", "F-003", "37 KR 904", "CMS-2026-094", True, "onaylandi", [
                ("Meşe Odun", "15 üstü", 21.0, "Ton", 3000.0, False),
            ]),
            (48, "C-002", "F-002", "14 AB 709", "YLD-2026-301", False, "onaylandi", [
                ("Çam Odun", "6-15cm arası", 19.5, "Ton", 2200.0, False),
            ]),
        ]

        cari_map = {c.firma_kodu: c.firma_adi for c in cariler}
        fab_map = {f.firma_kodu: f.firma_adi for f in fabrikalar}

        for gun_once, c_kod, f_kod, plaka, fis_no, aktif, bildirim_durum, kalemler in ornek_fisler:
            fis = Fis(
                tarih=bugun - timedelta(days=gun_once),
                sevk_eden_cari=cari_map[c_kod],
                cari_kodu=c_kod,
                sevk_yeri_fabrika=fab_map[f_kod],
                fabrika_kodu=f_kod,
                sevk_yeri_fis_no=fis_no,
                plaka_no=plaka,
                aktif_mi=aktif,
            )
            db.session.add(fis)
            db.session.flush()

            for agac, cap, miktar, birim, fiyat, stok_disi in kalemler:
                db.session.add(
                    FisDetayi(
                        fis_id=fis.id,
                        agac_cinsi=agac,
                        cap=cap,
                        miktar=miktar,
                        birim=birim,
                        birim_fiyat=fiyat,
                        toplam_tutar=round(miktar * fiyat, 2),
                        stok_disi=stok_disi,
                    )
                )
                if not stok_disi:
                    db.session.add(
                        StokBildirim(
                            tip="dusum",
                            cari_kodu=c_kod,
                            kalem=agac,
                            islem_miktari=miktar,
                            uygulanan_miktar=miktar if bildirim_durum == "onaylandi" else None,
                            birim=birim,
                            durum=bildirim_durum,
                            fis_id=fis.id,
                        )
                    )

        db.session.commit()
        print("[+] Demo verisi basariyla olusturuldu.")


if __name__ == "__main__":
    seed()

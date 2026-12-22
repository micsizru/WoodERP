r"""
WoodERP v2 Demo Veri Uretici
Kullanim: .\venv\Scripts\python.exe scripts/seed_demo.py
Tum tabloları temizleyip 6 aylik gercekci Anadolu orman urunleri ERP demo verisiyle doldurur:
- Birlesik is ortagi kartlari (Cari + Fabrika + 1 arsivli ornek cari)
- Malzeme anaverisi (urunler, caplar, birimler)
- Monotonik numara serileri (C-, F-, MAT-, SVK-YYYY-, MOV-YYYY-)
- 6 aylik sevkiyat fisleri (ABC / Pareto dagilimina uygun A/B/C urunler!)
- Mevcut stoklar (kritik, uyari, yeterli, hareketsiz ornekler!)
- Gelecek stok taahhutleri (gecikmis, bugun, yaklasan, teslim alindi)
- Degistirilemez stok hareket defteri (StockLedgerEntry)
- Islem gecmisi (AuditLog)
"""
from datetime import datetime, timedelta
from decimal import Decimal
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import create_app
from app.extensions import db
from app.models import (
    AuditLog,
    DimensionOption,
    DocumentSequence,
    Fis,
    FisDetayi,
    GelecekStok,
    MevcutStok,
    Partner,
    Product,
    StockLedgerEntry,
    StokBildirim,
)
from app.services.audit_service import AuditService
from app.services.master_data_service import MasterDataService
from app.services.sequence_service import SequenceService
from app.services.stok_service import StokService
from app.utils import get_istanbul_naive, istanbul_today, round_money, round_qty


def seed():
    app = create_app()
    with app.app_context():
        bugun = istanbul_today()
        simdi = get_istanbul_naive()

        # Temiz baslangic (FK sirasina uygun)
        AuditLog.query.delete()
        StockLedgerEntry.query.delete()
        StokBildirim.query.delete()
        FisDetayi.query.delete()
        Fis.query.delete()
        GelecekStok.query.delete()
        MevcutStok.query.delete()
        Partner.query.delete()
        Product.query.delete()
        DimensionOption.query.delete()
        DocumentSequence.query.delete()
        db.session.commit()

        # 1) Varsayilan urun/cap/birim anaverileri ve cekirdek seriler
        MasterDataService.ensure_defaults()
        SequenceService.ensure_core_sequences()
        prod_map = {p.name: p for p in Product.query.all()}

        # 2) Is ortaklari (Cari & Fabrika + 1 arsivli cari)
        partner_seeds = [
            ("cari", "Yenice Orman Kooperatifi", "Yenice", "9140238172", "Atatürk Cad. Orman İşletme Karşısı No:14, Yenice / Karabük", "info@yeniceormankoop.org.tr", "0370 766 12 40", "Ana kayın ve çam tedarikçisi.", True),
            ("cari", "Bolu Aladağ Orman Ürünleri Koop.", "Bolu", "1780452910", "Aladağ Mevkii Depo Sahası No:4, Merkez / Bolu", "sevkiyat@bolualadagkoop.com", "0374 215 48 90", "Yüksek sezonluk çam kapasitesi.", True),
            ("cari", "Dursunbey Çamlıca Kooperatifi", "Dursunbey", "3210894412", "İstasyon Mah. Keresteciler Sitesi B Blok No:9, Balıkesir", "iletisim@camlicakoop.org", "0266 662 33 18", "Kağıtlık ve ster bazlı düzenli sevkiyat.", True),
            ("cari", "Kastamonu Küre Orman Kooperatifi", "Küre", "5820193746", "Küre Yolu 3. Km Depo Alanı, Küre / Kastamonu", "muhasebe@kureorman.com", "0366 751 20 75", "Meşe ve kerestelik tedarik.", True),
            ("cari", "Devrek Eski Orman Kooperatifi", "Devrek", "4410998877", "Eski Depo Alanı, Devrek / Zonguldak", "arsiv@devrekkoop-demo.com", "0372 556 10 02", "Sözleşmesi sona erdi, arşivde tutuluyor.", False),
            ("fabrika", "Kronospan Kastamonu Entegre A.Ş.", "Kastamonu", "6080112233", "Organize Sanayi Bölgesi 2. Cadde No:18, Kastamonu", "kabul@kronospan-demo.com", "0366 214 90 00", "24 saat kantar kabulü mevcut.", True),
            ("fabrika", "Yıldız Entegre Kocaeli Tesisi", "Alemdar", "9480334455", "Arslanbey OSB 4. Sokak No:7, Kartepe / Kocaeli", "hammadde@yildiz-demo.com", "0262 351 40 20", "İrsaliye numarası girişte zorunlu.", True),
            ("fabrika", "Çamsan Ordu Ağaç Sanayi", "Ordu", "2410778899", "Uzunisa Köyü Mevkii, Altınordu / Ordu", "satinalma@camsan-demo.com", "0452 225 61 10", "Hafta içi 08:00-18:00 kabul.", True),
            ("fabrika", "Bandırma Kontrplak ve Kereste A.Ş.", "Bandırma", "1400556677", "Bursa Asfaltı 8. Km Sanayi Bölgesi, Bandırma", "lojistik@bandirmakereste.com", "0266 718 55 30", "Uzun boy tomruk kabul eder.", True),
        ]

        cari_codes = []
        fab_codes = []
        partner_names = {}
        for ptype, adi, vd, vn, adr, ep, tel, note, aktif in partner_seeds:
            kod = SequenceService.next_code("CARI" if ptype == "cari" else "FABRIKA")
            p = Partner(
                firma_kodu=kod,
                partner_type=ptype,
                firma_adi=adi,
                vergi_dairesi=vd,
                vergi_numarasi=vn,
                firma_adres=adr,
                e_posta=ep,
                telefon_no=tel,
                notes=note,
                aktif_mi=aktif,
            )
            db.session.add(p)
            partner_names[kod] = adi
            if ptype == "cari":
                cari_codes.append(kod)
            else:
                fab_codes.append(kod)
            AuditService.log(
                module="partner",
                action="create" if aktif else "archive",
                entity_type="Partner",
                entity_id=kod,
                summary=f"Kart oluşturuldu: {adi} ({kod})" + ("" if aktif else " [arşivli]"),
                created_at=simdi - timedelta(days=175),
            )
        db.session.flush()

        c1, c2, c3, c4 = cari_codes[0], cari_codes[1], cari_codes[2], cari_codes[3]
        f1, f2, f3, f4 = fab_codes[0], fab_codes[1], fab_codes[2], fab_codes[3]

        # 3) Mevcut stoklar (kritik, uyari, yeterli ve hareketsiz ornekler!)
        stok_seeds = [
            (c1, "Kayın Odun", Decimal("48.5000"), "Ton", Decimal("60.0000")),      # kritik (<60)
            (c1, "Ihlamur", Decimal("22.0000"), "m³", Decimal("15.0000")),          # yeterli
            (c2, "Çam Odun", Decimal("82.0000"), "Ton", Decimal("75.0000")),        # uyari (<= 75*1.35)
            (c2, "Kavak Odun", Decimal("145.0000"), "Ton", Decimal("25.0000")),     # hareketsiz/yeterli
            (c3, "Söğüt.Kib.Göb.Selvi Kavak", Decimal("165.0000"), "Ster", Decimal("25.0000")),
            (c4, "Meşe Odun", Decimal("96.0000"), "Ton", Decimal("50.0000")),       # yeterli
            (c4, "Diş Budak", Decimal("8.5000"), "m³", Decimal("15.0000")),         # kritik (<15)
            (c4, "Kestane Odun", Decimal("54.0000"), "Ton", Decimal("20.0000")),    # hareketsiz
        ]
        for ck, kalem, miktar, birim, min_s in stok_seeds:
            prod = prod_map.get(kalem)
            stk = MevcutStok(
                cari_kodu=ck,
                product_id=prod.id if prod else None,
                kalem=kalem,
                miktar=miktar,
                birim=birim,
                min_stok=min_s,
            )
            db.session.add(stk)
            db.session.flush()
            StokService.record_ledger(
                movement_type="manual_in",
                cari_kodu=ck,
                product_id=prod.id if prod else None,
                kalem=kalem,
                birim=birim,
                qty_before=Decimal("0.0000"),
                qty_change=miktar,
                qty_after=miktar,
                reference_type="mevcut_stok",
                reference_id=stk.id,
                reference_doc_no=f"STK-{stk.id}",
                note="Dönem başı açılış stoğu",
                entry_date=simdi - timedelta(days=150),
            )

        # 4) Gelecek stok taahhutleri
        future_seeds = [
            (c1, "Kayın Odun", Decimal("55.0000"), "Ton", bugun - timedelta(days=12), "teslim_alindi", "Zamanında teslim alındı."),
            (c1, "Kayın Odun", Decimal("40.0000"), "Ton", bugun - timedelta(days=2), "bekliyor", "Hava muhalefeti nedeniyle 2 gün gecikti."),
            (c2, "Çam Odun", Decimal("65.0000"), "Ton", bugun, "bekliyor", "Bugün kantar girişi bekleniyor."),
            (c3, "Söğüt.Kib.Göb.Selvi Kavak", Decimal("80.0000"), "Ster", bugun + timedelta(days=6), "bekliyor", "Haftalık taahhüt partisi."),
            (c4, "Diş Budak", Decimal("24.0000"), "m³", bugun + timedelta(days=9), "bekliyor", "Kritik eşik için acil takviye."),
        ]
        future_objs = []
        for ck, kalem, miktar, birim, tarih, durum, note in future_seeds:
            prod = prod_map.get(kalem)
            g = GelecekStok(
                cari_kodu=ck,
                product_id=prod.id if prod else None,
                kalem=kalem,
                miktar=miktar,
                birim=birim,
                teslim_tarihi=tarih,
                durum=durum,
                notes=note,
            )
            db.session.add(g)
            future_objs.append(g)
        db.session.flush()

        db.session.add(
            StokBildirim(
                tip="ekleme",
                cari_kodu=c1,
                product_id=prod_map["Kayın Odun"].id,
                kalem="Kayın Odun",
                islem_miktari=Decimal("55.0000"),
                uygulanan_miktar=Decimal("55.0000"),
                birim="Ton",
                durum="onaylandi",
                gelecek_stok_id=future_objs[0].id,
                note="Açılış dönemi teslimatı onaylandı",
                processed_at=simdi - timedelta(days=11),
                processed_by="admin",
            )
        )

        # 5) 6 aya yayilan sevkiyat fisleri (ABC / Pareto dagilimina uygun!)
        # A sinifi: Kayın Odun & Çam Odun; B sinifi: Meşe Odun & Söğüt; C sinifi: Ihlamur, Diş Budak, Çınar
        shipment_seeds = [
            # gun_once, cari, fabrika, plaka, fis_no, aktif, bildirim_durum, notes, items
            (0, c1, f1, "78 YN 412", "KRN-2026-981", True, "bekliyor", "Kantar nem ölçümü normal.", [
                ("Kayın Odun", "15 üstü", "28.5", "Ton", "2850.00", False),
                ("Ihlamur", "15 üstü", "6.0", "m³", "4200.00", False),
            ]),
            (2, c2, f2, "14 AB 709", "YLD-2026-510", True, "bekliyor", None, [
                ("Çam Odun", "6-15cm arası", "31.2", "Ton", "2350.00", False),
            ]),
            (5, c1, f1, "78 YN 108", "KRN-2026-950", True, "onaylandi", "Düzenli haftalık sevkiyat.", [
                ("Kayın Odun", "15 üstü", "32.0", "Ton", "2850.00", False),
            ]),
            (9, c4, f3, "37 KR 218", "CMS-2026-245", True, "onaylandi", None, [
                ("Meşe Odun", "15 üstü", "24.5", "Ton", "3100.00", False),
                ("Diş Budak", "6-15cm arası", "4.0", "m³", "4800.00", False),
            ]),
            (14, c2, f2, "14 BL 882", "YLD-2026-490", True, "onaylandi", None, [
                ("Çam Odun", "15 üstü", "34.0", "Ton", "2380.00", False),
            ]),
            (19, c3, f4, "10 DR 554", "BND-2026-302", True, "onaylandi", "Kağıtlık parti.", [
                ("Söğüt.Kib.Göb.Selvi Kavak", "6-15cm arası", "38.0", "Ster", "1650.00", False),
            ]),
            (24, c1, f1, "78 YN 412", "KRN-2026-912", True, "onaylandi", None, [
                ("Kayın Odun", "15 üstü", "30.0", "Ton", "2800.00", False),
            ]),
            (32, c2, f1, "14 AB 709", "KRN-2026-880", True, "onaylandi", None, [
                ("Çam Odun", "6-15cm arası", "33.5", "Ton", "2300.00", False),
                ("Çam Odun (Yanık Saha)", "6cm altı", "14.0", "Ton", "1950.00", True),
            ]),
            (41, c1, f2, "78 YN 108", "YLD-2026-440", True, "onaylandi", None, [
                ("Kayın Odun", "15 üstü", "35.0", "Ton", "2780.00", False),
            ]),
            (48, c4, f3, "37 KR 904", "CMS-2026-198", True, "onaylandi", None, [
                ("Meşe Odun", "15 üstü", "26.0", "Ton", "3050.00", False),
            ]),
            (63, c1, f1, "78 YN 412", "KRN-2026-811", True, "onaylandi", None, [
                ("Kayın Odun", "15 üstü", "42.0", "Ton", "2700.00", False),
            ]),
            (72, c2, f2, "14 BL 882", "YLD-2026-388", True, "onaylandi", None, [
                ("Çam Odun", "15 üstü", "36.0", "Ton", "2250.00", False),
            ]),
            (84, c3, f4, "10 DR 301", "BND-2026-221", True, "onaylandi", None, [
                ("Söğüt.Kib.Göb.Selvi Kavak", "6-15cm arası", "32.0", "Ster", "1620.00", False),
            ]),
            (96, c1, f1, "78 YN 108", "KRN-2026-740", True, "onaylandi", None, [
                ("Kayın Odun", "15 üstü", "38.0", "Ton", "2680.00", False),
                ("Çınar Odun", "-", "10.0", "Ton", "2100.00", True),
            ]),
            (108, c2, f3, "14 AB 709", "CMS-2026-140", True, "onaylandi", None, [
                ("Çam Odun", "6-15cm arası", "29.0", "Ton", "2200.00", False),
            ]),
            (126, c1, f1, "78 YN 412", "KRN-2026-660", True, "onaylandi", None, [
                ("Kayın Odun", "15 üstü", "33.0", "Ton", "2600.00", False),
            ]),
            (142, c4, f2, "37 KR 218", "YLD-2026-290", True, "onaylandi", None, [
                ("Meşe Odun", "15 üstü", "22.0", "Ton", "2950.00", False),
            ]),
            (158, c2, f1, "14 BL 882", "KRN-2026-601", False, "onaylandi", "Arşivlenmiş test sevkiyatı.", [
                ("Çam Odun", "6-15cm arası", "24.0", "Ton", "2150.00", False),
            ]),
        ]

        for gun_once, ck, fk, plaka, fis_no, aktif, b_durum, note, items in shipment_seeds:
            doc_no = SequenceService.next_code("FIS")
            fis_date = bugun - timedelta(days=gun_once)
            created_dt = datetime.combine(fis_date, datetime.min.time()) + timedelta(hours=10, minutes=30)
            toplam = Decimal("0.00")
            fis = Fis(
                doc_no=doc_no,
                tarih=fis_date,
                sevk_eden_cari=partner_names[ck],
                cari_kodu=ck,
                sevk_yeri_fabrika=partner_names[fk],
                fabrika_kodu=fk,
                sevk_yeri_fis_no=fis_no,
                plaka_no=plaka,
                notes=note,
                toplam_tutar=Decimal("0.00"),
                kalem_sayisi=len(items),
                aktif_mi=aktif,
                created_at=created_dt,
                updated_at=created_dt,
            )
            db.session.add(fis)
            db.session.flush()

            for agac, cap, miktar_s, birim, fiyat_s, stok_disi in items:
                miktar = round_qty(miktar_s)
                fiyat = round_money(fiyat_s)
                satir_tutar = round_money(miktar * fiyat)
                toplam += satir_tutar
                prod = prod_map.get(agac)
                fis.detaylar.append(
                    FisDetayi(
                        product_id=prod.id if prod else None,
                        agac_cinsi=agac,
                        cap=cap,
                        miktar=miktar,
                        birim=birim,
                        birim_fiyat=fiyat,
                        toplam_tutar=satir_tutar,
                        stok_disi=stok_disi,
                    )
                )
                if not stok_disi:
                    b = StokBildirim(
                        tip="dusum",
                        cari_kodu=ck,
                        product_id=prod.id if prod else None,
                        kalem=agac,
                        islem_miktari=miktar,
                        uygulanan_miktar=miktar if b_durum == "onaylandi" else None,
                        birim=birim,
                        durum=b_durum,
                        fis_id=fis.id,
                        processed_at=created_dt + timedelta(hours=2) if b_durum == "onaylandi" else None,
                        processed_by="admin" if b_durum == "onaylandi" else None,
                        created_at=created_dt,
                        updated_at=created_dt,
                    )
                    db.session.add(b)
                    if b_durum == "onaylandi" and aktif:
                        # Ornek defter hareketi (demo amacli tutarli gecmis)
                        StokService.record_ledger(
                            movement_type="dispatch_out",
                            cari_kodu=ck,
                            product_id=prod.id if prod else None,
                            kalem=agac,
                            birim=birim,
                            qty_before=miktar + Decimal("100.0000"),
                            qty_change=-miktar,
                            qty_after=Decimal("100.0000"),
                            reference_type="fis",
                            reference_id=fis.id,
                            reference_doc_no=doc_no,
                            note=f"Sevkiyat onaylandı ({fis_no})",
                            entry_date=created_dt + timedelta(hours=2),
                        )

            fis.toplam_tutar = round_money(toplam)
            AuditService.log(
                module="fis",
                action="create" if aktif else "archive",
                entity_type="Fis",
                entity_id=doc_no,
                summary=f"Sevkiyat fişi kaydedildi: {doc_no} ({partner_names[ck]} → {partner_names[fk]}, {fis.toplam_tutar} ₺)",
                changes={"plaka_no": plaka, "kalem_sayisi": len(items), "toplam_tutar": fis.toplam_tutar},
                created_at=created_dt,
            )

        db.session.commit()
        print("[+] WoodERP v2 demo verisi basariyla olusturuldu.")


if __name__ == "__main__":
    seed()

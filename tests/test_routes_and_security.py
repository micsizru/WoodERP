def test_pages_render_with_h1_and_health_check(client):
    routes = [
        "/",
        "/yeni_fis",
        "/fisleri_goruntule",
        "/kartlar",
        "/stoklar",
        "/stok_hareketleri",
        "/raporlar",
        "/analiz",
        "/sistem?tab=audit",
        "/sistem?tab=anaveri",
        "/sistem?tab=seriler",
        "/sistem?tab=yedek",
    ]
    for route in routes:
        res = client.get(route)
        assert res.status_code == 200, f"{route} returned {res.status_code}"
        html = res.get_data(as_text=True)
        assert "<h1" in html, f"{route} missing <h1>"

    # Eski /stoklar?tab=gecmis linki yeni bagimsiz /stok_hareketleri sayfasina yonlendirilmeli
    old = client.get("/stoklar?tab=gecmis", follow_redirects=False)
    assert old.status_code == 302
    assert "/stok_hareketleri" in old.headers["Location"]

    # /stoklar sayfasinda artik 4. gecmis sekmesi olmamali
    stok_html = client.get("/stoklar").get_data(as_text=True)
    assert 'id="gecmis-tab"' not in stok_html

    # /sistem?tab=yedek tek bir birlesik geri yukleme panelinde .db ve .json kabul etmeli
    yedek_html = client.get("/sistem?tab=yedek").get_data(as_text=True)
    assert 'accept=".db,.json"' in yedek_html

    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"


def test_branded_404_page_and_api_json_404(client):
    res_html = client.get("/olmayan-bir-sayfa")
    assert res_html.status_code == 404
    assert "Sayfa Bulunamadı" in res_html.get_data(as_text=True)

    res_api = client.get("/api/olmayan")
    assert res_api.status_code == 404
    assert res_api.get_json()["durum"] == "hata"


def test_csrf_blocks_unauthenticated_post_without_token(csrf_client):
    res = csrf_client.post("/kart_ekle/cari", data={"firma_adi": "Test"})
    assert res.status_code == 400


def test_stok_onayla_preserves_bekleyen_tab(client):
    from app.extensions import db
    from app.models import Partner, StokBildirim

    db.session.add(Partner(firma_kodu="C-001", partner_type="cari", firma_adi="Test Koop", aktif_mi=True))
    b = StokBildirim(
        tip="dusum",
        cari_kodu="C-001",
        kalem="Kayın Odun",
        islem_miktari=5,
        birim="Ton",
        durum="bekliyor",
    )
    db.session.add(b)
    db.session.commit()

    res = client.post(f"/stok_onayla/{b.id}", data={"tab": "bekleyen"}, follow_redirects=False)
    assert res.status_code == 302
    assert "/stoklar?tab=bekleyen" in res.headers["Location"]

    page = client.get("/stoklar?tab=bekleyen")
    html = page.get_data(as_text=True)
    assert 'id="bekleyen-tab"' in html
    assert 'class="tab-pane fade show active" id="bekleyen"' in html

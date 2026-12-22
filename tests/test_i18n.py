import os
import re
from app.constants import AGAC_CINSLERI, BIRIMLER, CAPLER
from app.extensions import db
from app.i18n import _TRANSLATIONS, DEFAULT_LANG, SUPPORTED_LANGS, t, t_domain
from app.models import Partner, StokBildirim


def test_translation_catalogs_have_identical_keys_and_domain_coverage():
    assert set(SUPPORTED_LANGS) == {"tr", "ru"}
    tr_keys = set(_TRANSLATIONS["tr"].keys())
    ru_keys = set(_TRANSLATIONS["ru"].keys())

    assert tr_keys == ru_keys, (
        f"Missing in ru: {tr_keys - ru_keys}, Missing in tr: {ru_keys - tr_keys}"
    )
    assert all(isinstance(v, str) and v.strip() for v in _TRANSLATIONS["tr"].values())
    assert all(isinstance(v, str) and v.strip() for v in _TRANSLATIONS["ru"].values())

    for wood in AGAC_CINSLERI:
        assert f"wood.{wood}" in tr_keys
        assert f"wood.{wood}" in ru_keys
    for cap in CAPLER:
        assert f"diameter.{cap}" in tr_keys
        assert f"diameter.{cap}" in ru_keys
    for birim in BIRIMLER:
        assert f"unit.{birim}" in tr_keys
        assert f"unit.{birim}" in ru_keys


def test_all_referenced_translation_keys_exist_in_catalogs():
    app_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    key_pattern = re.compile(r"""(?:window\.)?\bt\(\s*['"]([a-zA-Z0-9_.-]+)['"]""")
    missing = []

    for root, _, files in os.walk(app_dir):
        for fname in files:
            if not fname.endswith((".py", ".html", ".js")):
                continue
            fpath = os.path.join(root, fname)
            with open(fpath, "r", encoding="utf-8") as fh:
                content = fh.read()
            for match in key_pattern.finditer(content):
                key = match.group(1)
                if key not in _TRANSLATIONS["tr"] or key not in _TRANSLATIONS["ru"]:
                    missing.append((os.path.relpath(fpath, app_dir), key))

    assert not missing, f"Missing translation keys referenced in source: {missing}"


def test_missing_key_and_partial_lang_fallback(monkeypatch):
    assert t("missing.sample.key", lang="ru") == "missing.sample.key"
    assert t("missing.sample.key", lang="tr") == "missing.sample.key"

    ru_copy = dict(_TRANSLATIONS["ru"])
    ru_copy.pop("nav.home", None)
    monkeypatch.setitem(_TRANSLATIONS, "ru", ru_copy)
    assert t("nav.home", lang="ru") == _TRANSLATIONS[DEFAULT_LANG]["nav.home"]


def test_default_lang_is_tr_and_navbar_has_switcher(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert '<html lang="tr">' in html
    assert '/set-lang/tr' in html
    assert '/set-lang/ru' in html
    assert "Sevkiyat Yönetim Paneli" in html
    assert "window.I18N" in html


def test_set_lang_switches_session_and_redirects_safely_via_referrer(client):
    res = client.get(
        "/set-lang/ru",
        headers={"Referer": "http://localhost/stoklar?tab=bekleyen"},
        follow_redirects=False,
    )
    assert res.status_code == 302
    assert res.headers["Location"].endswith("/stoklar?tab=bekleyen")

    with client.session_transaction() as sess:
        assert sess["lang"] == "ru"

    # External referrer must not trigger open redirect
    ext = client.get(
        "/set-lang/tr",
        headers={"Referer": "https://evil.example.com/login"},
        follow_redirects=False,
    )
    assert ext.status_code == 302
    assert ext.headers["Location"] in ("/", "http://localhost/")

    # Invalid language code is ignored safely without crashing
    bad = client.get("/set-lang/de", follow_redirects=False)
    assert bad.status_code == 302
    with client.session_transaction() as sess:
        assert sess["lang"] == "tr"


def test_russian_pages_flash_and_domain_option_values(client):
    client.get("/set-lang/ru")

    for route in ["/", "/yeni_fis", "/fisleri_goruntule", "/kartlar", "/stoklar", "/raporlar", "/analiz", "/sistem"]:
        res = client.get(route)
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        assert '<html lang="ru">' in html
        assert "<h1" in html

    home_html = client.get("/").get_data(as_text=True)
    assert "Панель управления отгрузками" in home_html
    assert "Главная" in home_html

    # Select option values stay canonical DB keys while labels are Russian
    stok_html = client.get("/stoklar").get_data(as_text=True)
    assert '<option value="Kayın Odun">Бук</option>' in stok_html
    assert '<option value="Ton">Тонна</option>' in stok_html
    assert t_domain("wood", "Kayın Odun", lang="ru") == "Бук"

    # Flash message is translated in RU session
    res_flash = client.post(
        "/kart_ekle/cari",
        data={"firma_adi": "ООО Лес"},
        follow_redirects=True,
    )
    assert res_flash.status_code == 200
    flash_html = res_flash.get_data(as_text=True)
    assert "Контрагент: карточка успешно добавлена." in flash_html

    # JSON API validation error is translated in RU session
    res_api = client.post("/yeni_fis", json={"kalemler": []})
    assert res_api.status_code == 400
    assert "обязательно" in res_api.get_json()["mesaj"]

    # 404 page renders in RU
    res_404 = client.get("/nonexistent-page-check")
    assert res_404.status_code == 404
    assert "Страница не найдена" in res_404.get_data(as_text=True)


def test_flash_approval_message_in_russian(client, app):
    with app.app_context():
        db.session.add(Partner(firma_kodu="C-001", partner_type="cari", firma_adi="Тест Кооп", aktif_mi=True))
        b = StokBildirim(
            tip="dusum",
            cari_kodu="C-001",
            kalem="Kayın Odun",
            islem_miktari=5.0,
            birim="Ton",
            durum="bekliyor",
        )
        db.session.add(b)
        db.session.commit()
        bildirim_id = b.id

    client.get("/set-lang/ru")
    res = client.post(
        f"/stok_onayla/{bildirim_id}",
        data={"tab": "bekleyen"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert "Складская операция успешно подтверждена." in res.get_data(as_text=True)

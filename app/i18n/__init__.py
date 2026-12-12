import json
import os
from flask import has_request_context, session

SUPPORTED_LANGS = ("tr", "ru")
DEFAULT_LANG = "tr"

_I18N_DIR = os.path.dirname(os.path.abspath(__file__))


def _flatten_dict(data: dict, prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            flat.update(_flatten_dict(value, full_key))
        else:
            flat[full_key] = str(value)
    return flat


def _load_translations() -> dict[str, dict[str, str]]:
    catalog: dict[str, dict[str, str]] = {}
    for lang in SUPPORTED_LANGS:
        path = os.path.join(_I18N_DIR, f"{lang}.json")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            catalog[lang] = _flatten_dict(raw) if isinstance(raw, dict) else {}
        except (OSError, json.JSONDecodeError):
            catalog[lang] = {}
    return catalog


_TRANSLATIONS: dict[str, dict[str, str]] = _load_translations()


def get_current_lang() -> str:
    """Aktif oturum dilini döndürür; istek bağlamı yoksa veya geçersizse varsayılanı verir."""
    if has_request_context():
        lang = session.get("lang", DEFAULT_LANG)
        if lang in SUPPORTED_LANGS:
            return lang
    return DEFAULT_LANG


def set_current_lang(lang: str) -> str:
    """Geçerli bir dil kodu verilmişse oturuma kaydeder ve aktif dili döndürür."""
    normalized = (lang or "").strip().lower()
    if normalized in SUPPORTED_LANGS:
        if has_request_context():
            session["lang"] = normalized
        return normalized
    return get_current_lang()


def t(key: str, lang: str | None = None, **kwargs) -> str:
    """Verilen anahtar için aktif dildeki (yoksa TR, o da yoksa anahtarın kendisi) metni döndürür."""
    target_lang = lang if lang in SUPPORTED_LANGS else get_current_lang()
    text = _TRANSLATIONS.get(target_lang, {}).get(key)
    if text is None or text == "":
        text = _TRANSLATIONS.get(DEFAULT_LANG, {}).get(key)
    if text is None or text == "":
        text = key

    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            return text
    return text


def t_domain(category: str, value: str, lang: str | None = None) -> str:
    """Sabit alan değerlerini (ağaç cinsi, çap, birim) DB değerini bozmadan arayüz diline çevirir."""
    if not value:
        return value
    key = f"{category}.{value}"
    target_lang = lang if lang in SUPPORTED_LANGS else get_current_lang()
    text = _TRANSLATIONS.get(target_lang, {}).get(key)
    if text is None or text == "":
        text = _TRANSLATIONS.get(DEFAULT_LANG, {}).get(key)
    return text if text is not None and text != "" else value


def get_months(lang: str | None = None) -> list[str]:
    """1..12 indeksli ay adları listesini aktif dilde döndürür (0. eleman boş)."""
    return [""] + [t(f"months.{i}", lang=lang) for i in range(1, 13)]


def get_js_translations(lang: str | None = None) -> dict:
    """Ön yüz JS dosyalarının ihtiyaç duyduğu çevirileri düz sözlük + yardımcı diziler olarak döndürür."""
    target_lang = lang if lang in SUPPORTED_LANGS else get_current_lang()
    default_map = _TRANSLATIONS.get(DEFAULT_LANG, {})
    lang_map = _TRANSLATIONS.get(target_lang, {})

    prefixes = ("js.", "excel.", "wood.", "diameter.", "unit.")
    payload: dict = {}
    for key in default_map:
        if key.startswith(prefixes):
            val = lang_map.get(key)
            payload[key] = val if val is not None and val != "" else default_map[key]
    for key, val in lang_map.items():
        if key.startswith(prefixes) and key not in payload:
            payload[key] = val

    payload["months"] = get_months(lang=target_lang)
    return payload

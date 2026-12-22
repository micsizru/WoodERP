"""Merkezi kullanici/aktor baglami.

Giris ekrani eklendiginde yalnizca `get_current_actor()` fonksiyonu oturumdaki
kullaniciyi dondurecek sekilde guncellenir; tum servis ve audit kayitlari otomatik uyum saglar.
"""

DEFAULT_ACTOR = "admin"


def get_current_actor() -> str:
    """Aktif islemi yapan kullanici adini dondurur (kimlik dogrulama eklenene kadar 'admin')."""
    return DEFAULT_ACTOR

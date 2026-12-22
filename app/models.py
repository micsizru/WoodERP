from decimal import Decimal
import json
from sqlalchemy import CheckConstraint
from .extensions import db
from .security_context import get_current_actor
from .utils import get_istanbul_naive, istanbul_today


class TimestampMixin:
    """Tum kayitlara olusturulma ve son guncelleme zaman damgasi ekler."""

    created_at = db.Column(
        db.DateTime, nullable=False, default=get_istanbul_naive, index=True
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=get_istanbul_naive,
        onupdate=get_istanbul_naive,
    )


class AuditMixin(TimestampMixin):
    """Zaman damgalarina ek olarak islemi yapan aktor (simdilik 'admin') bilgisini tutar."""

    created_by = db.Column(
        db.String(64), nullable=False, default=get_current_actor, server_default="admin"
    )
    updated_by = db.Column(
        db.String(64),
        nullable=False,
        default=get_current_actor,
        onupdate=get_current_actor,
        server_default="admin",
    )


class DocumentSequence(db.Model):
    """Monotonik ERP numara serileri (silinen kayitlarin kodlari asla tekrar verilmez)."""

    __tablename__ = "document_sequence"

    series_key = db.Column(db.String(30), primary_key=True)
    prefix = db.Column(db.String(20), nullable=False)
    last_number = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )
    padding = db.Column(db.Integer, nullable=False, default=3, server_default="3")
    description = db.Column(db.String(120), nullable=True)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=get_istanbul_naive,
        onupdate=get_istanbul_naive,
    )

    def preview_next(self) -> str:
        return f"{self.prefix}{self.last_number + 1:0{self.padding}d}"


class Partner(AuditMixin, db.Model):
    """Birlesik is ortagi karti (SAP Business Partner / Dolibarr Thirdparty modeli).

    `firma_kodu` degistirilemez benzersiz is anahtaridir (`C-001`, `F-001`).
    `partner_type`: 'cari' (tedarikci/kooperatif) veya 'fabrika' (musteri/sevk yeri).
    """

    __tablename__ = "business_partner"
    __table_args__ = (
        CheckConstraint(
            "partner_type IN ('cari', 'fabrika')", name="partner_type_valid"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    firma_kodu = db.Column(db.String(20), unique=True, nullable=False, index=True)
    partner_type = db.Column(db.String(20), nullable=False, index=True)
    firma_adi = db.Column(db.String(200), nullable=False, index=True)
    vergi_dairesi = db.Column(db.String(100), nullable=True)
    vergi_numarasi = db.Column(db.String(50), nullable=True)
    firma_adres = db.Column(db.Text, nullable=True)
    e_posta = db.Column(db.String(100), nullable=True)
    telefon_no = db.Column(db.String(30), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    aktif_mi = db.Column(
        db.Boolean, default=True, server_default=db.text("1"), nullable=False, index=True
    )

    def __repr__(self):
        return f"<Partner {self.partner_type}:{self.firma_kodu} - {self.firma_adi}>"


class Product(AuditMixin, db.Model):
    """Genisletilebilir malzeme anaverisi (ERPNext Item / SAP Material Master)."""

    __tablename__ = "product"
    __table_args__ = (
        CheckConstraint("min_stock_level >= 0", name="product_min_stock_nonneg"),
    )

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), unique=True, nullable=False, index=True)
    category = db.Column(
        db.String(60),
        nullable=False,
        default="Odun / Tomruk",
        server_default="Odun / Tomruk",
        index=True,
    )
    default_unit = db.Column(
        db.String(20), nullable=False, default="Ton", server_default="Ton"
    )
    default_price = db.Column(db.Numeric(14, 2), nullable=True)
    min_stock_level = db.Column(
        db.Numeric(14, 4),
        nullable=False,
        default=Decimal("0"),
        server_default="0",
    )
    description = db.Column(db.String(255), nullable=True)
    is_active = db.Column(
        db.Boolean, default=True, server_default=db.text("1"), nullable=False, index=True
    )

    def __repr__(self):
        return f"<Product {self.code} - {self.name}>"


class DimensionOption(TimestampMixin, db.Model):
    """Arayuzden yonetilebilen cap ve birim secenekleri."""

    __tablename__ = "dimension_option"
    __table_args__ = (
        db.UniqueConstraint("group_type", "name", name="uq_dimension_group_name"),
        CheckConstraint("group_type IN ('cap', 'birim')", name="dimension_group_valid"),
    )

    id = db.Column(db.Integer, primary_key=True)
    group_type = db.Column(db.String(20), nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    is_active = db.Column(
        db.Boolean, default=True, server_default=db.text("1"), nullable=False, index=True
    )

    def __repr__(self):
        return f"<DimensionOption {self.group_type}:{self.name}>"


class Fis(AuditMixin, db.Model):
    """Sevkiyat belgesi basligi (ERPNext Delivery Note / Dispatch Document)."""

    __tablename__ = "fis"

    id = db.Column(db.Integer, primary_key=True)
    doc_no = db.Column(db.String(30), unique=True, nullable=False, index=True)
    tarih = db.Column(db.Date, nullable=False, default=istanbul_today, index=True)
    sevk_eden_cari = db.Column(db.String(200), nullable=False)
    cari_kodu = db.Column(
        db.String(20),
        db.ForeignKey("business_partner.firma_kodu"),
        nullable=True,
        index=True,
    )
    sevk_yeri_fabrika = db.Column(db.String(200), nullable=False)
    fabrika_kodu = db.Column(
        db.String(20),
        db.ForeignKey("business_partner.firma_kodu"),
        nullable=True,
        index=True,
    )
    sevk_yeri_fis_no = db.Column(db.String(100), nullable=False, index=True)
    plaka_no = db.Column(db.String(50), nullable=False, index=True)
    notes = db.Column(db.Text, nullable=True)
    toplam_tutar = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0",
    )
    kalem_sayisi = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    aktif_mi = db.Column(
        db.Boolean, default=True, server_default=db.text("1"), nullable=False, index=True
    )

    cari = db.relationship("Partner", foreign_keys=[cari_kodu])
    fabrika = db.relationship("Partner", foreign_keys=[fabrika_kodu])

    detaylar = db.relationship(
        "FisDetayi",
        backref="fis",
        lazy=True,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    bildirimler = db.relationship(
        "StokBildirim",
        backref="fis_rel",
        lazy=True,
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="StokBildirim.fis_id",
    )

    @property
    def guncel_sevk_eden_cari(self):
        return self.cari.firma_adi if self.cari else self.sevk_eden_cari

    @property
    def guncel_sevk_yeri_fabrika(self):
        return self.fabrika.firma_adi if self.fabrika else self.sevk_yeri_fabrika

    @property
    def stok_durumu(self) -> str:
        """Iliskili stok bildirimlerine gore ozet stok durumunu dondurur."""
        if not self.bildirimler:
            return "stok_disi"
        durumlar = {b.durum for b in self.bildirimler}
        if durumlar == {"onaylandi"}:
            return "onaylandi"
        if durumlar == {"bekliyor"}:
            return "bekliyor"
        if durumlar == {"reddedildi"}:
            return "reddedildi"
        if "bekliyor" in durumlar:
            return "kismi"
        return "onaylandi"

    def __repr__(self):
        return f"<Fis {self.doc_no} – {self.plaka_no}>"


class FisDetayi(db.Model):
    __tablename__ = "fis_detayi"
    __table_args__ = (
        CheckConstraint("miktar > 0", name="fis_detayi_miktar_pos"),
        CheckConstraint("birim_fiyat >= 0", name="fis_detayi_fiyat_nonneg"),
        CheckConstraint("toplam_tutar >= 0", name="fis_detayi_tutar_nonneg"),
    )

    id = db.Column(db.Integer, primary_key=True)
    fis_id = db.Column(
        db.Integer,
        db.ForeignKey("fis.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    agac_cinsi = db.Column(db.String(120), nullable=False)
    cap = db.Column(db.String(60), nullable=False)
    miktar = db.Column(db.Numeric(14, 4), nullable=False)
    birim = db.Column(db.String(20), nullable=False)
    birim_fiyat = db.Column(db.Numeric(14, 2), nullable=False)
    toplam_tutar = db.Column(db.Numeric(14, 2), nullable=False)
    stok_disi = db.Column(
        db.Boolean, default=False, server_default=db.text("0"), nullable=False
    )

    product = db.relationship("Product", foreign_keys=[product_id])

    def __repr__(self):
        return f"<FisDetayi {self.id} – {self.agac_cinsi}>"


class MevcutStok(AuditMixin, db.Model):
    """Anlik cari/depo stok bakiyesi (ERPNext Bin)."""

    __tablename__ = "mevcut_stok"
    __table_args__ = (
        db.UniqueConstraint(
            "cari_kodu", "kalem", "birim", name="uq_mevcut_stok_cari_kalem_birim"
        ),
        CheckConstraint("miktar >= 0", name="mevcut_stok_miktar_nonneg"),
    )

    id = db.Column(db.Integer, primary_key=True)
    cari_kodu = db.Column(
        db.String(20),
        db.ForeignKey("business_partner.firma_kodu"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    kalem = db.Column(db.String(120), nullable=False)
    miktar = db.Column(db.Numeric(14, 4), nullable=False, default=Decimal("0"))
    birim = db.Column(db.String(20), nullable=False, default="Ton")
    min_stok = db.Column(db.Numeric(14, 4), nullable=True)

    cari = db.relationship("Partner", foreign_keys=[cari_kodu])
    product = db.relationship("Product", foreign_keys=[product_id])


class GelecekStok(AuditMixin, db.Model):
    """Planlanan / gelecek stok taahhudu."""

    __tablename__ = "gelecek_stok"
    __table_args__ = (
        CheckConstraint("miktar > 0", name="gelecek_stok_miktar_pos"),
        CheckConstraint(
            "durum IN ('bekliyor', 'teslim_alindi', 'iptal')",
            name="gelecek_stok_durum_valid",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    cari_kodu = db.Column(
        db.String(20),
        db.ForeignKey("business_partner.firma_kodu"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    kalem = db.Column(db.String(120), nullable=False)
    miktar = db.Column(db.Numeric(14, 4), nullable=False)
    birim = db.Column(db.String(20), nullable=False)
    teslim_tarihi = db.Column(db.Date, nullable=False, index=True)
    durum = db.Column(
        db.String(20),
        nullable=False,
        default="bekliyor",
        server_default="bekliyor",
        index=True,
    )
    notes = db.Column(db.Text, nullable=True)

    cari = db.relationship("Partner", foreign_keys=[cari_kodu])
    product = db.relationship("Product", foreign_keys=[product_id])
    bildirimler = db.relationship(
        "StokBildirim",
        backref="gelecek_stok_rel",
        lazy=True,
        foreign_keys="StokBildirim.gelecek_stok_id",
    )


class StokBildirim(TimestampMixin, db.Model):
    """Onay bekleyen ve islenmis stok hareket bildirimleri."""

    __tablename__ = "stok_bildirim"
    __table_args__ = (
        CheckConstraint("tip IN ('dusum', 'ekleme')", name="stok_bildirim_tip_valid"),
        CheckConstraint(
            "durum IN ('bekliyor', 'onaylandi', 'reddedildi')",
            name="stok_bildirim_durum_valid",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    tip = db.Column(db.String(20), nullable=False)
    cari_kodu = db.Column(
        db.String(20),
        db.ForeignKey("business_partner.firma_kodu"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    kalem = db.Column(db.String(120), nullable=False)
    islem_miktari = db.Column(db.Numeric(14, 4), nullable=False)
    uygulanan_miktar = db.Column(db.Numeric(14, 4), nullable=True)
    birim = db.Column(
        db.String(20), nullable=False, default="Ton", server_default="Ton"
    )
    durum = db.Column(
        db.String(20),
        nullable=False,
        default="bekliyor",
        server_default="bekliyor",
        index=True,
    )
    fis_id = db.Column(
        db.Integer,
        db.ForeignKey("fis.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    gelecek_stok_id = db.Column(
        db.Integer,
        db.ForeignKey("gelecek_stok.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    note = db.Column(db.String(255), nullable=True)
    processed_at = db.Column(db.DateTime, nullable=True)
    processed_by = db.Column(db.String(64), nullable=True)

    cari = db.relationship("Partner", foreign_keys=[cari_kodu])
    product = db.relationship("Product", foreign_keys=[product_id])


class StockLedgerEntry(db.Model):
    """Degistirilemez (append-only) stok hareket defteri (SAP MATDOC / ERPNext Stock Ledger)."""

    __tablename__ = "stock_ledger"

    id = db.Column(db.Integer, primary_key=True)
    entry_no = db.Column(db.String(30), unique=True, nullable=False, index=True)
    entry_date = db.Column(
        db.DateTime, nullable=False, default=get_istanbul_naive, index=True
    )
    movement_type = db.Column(db.String(30), nullable=False, index=True)
    cari_kodu = db.Column(
        db.String(20),
        db.ForeignKey("business_partner.firma_kodu"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    kalem = db.Column(db.String(120), nullable=False)
    birim = db.Column(db.String(20), nullable=False)
    qty_before = db.Column(db.Numeric(14, 4), nullable=False)
    qty_change = db.Column(db.Numeric(14, 4), nullable=False)
    qty_after = db.Column(db.Numeric(14, 4), nullable=False)
    reference_type = db.Column(db.String(30), nullable=True)
    reference_id = db.Column(db.Integer, nullable=True)
    reference_doc_no = db.Column(db.String(40), nullable=True)
    note = db.Column(db.String(255), nullable=True)
    actor = db.Column(
        db.String(64),
        nullable=False,
        default=get_current_actor,
        server_default="admin",
        index=True,
    )

    cari = db.relationship("Partner", foreign_keys=[cari_kodu])
    product = db.relationship("Product", foreign_keys=[product_id])


class AuditLog(db.Model):
    """Sistem genelinde degisiklik ve islem gecmisi ('Kim, ne zaman, ne yapti?')."""

    __tablename__ = "audit_log"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=get_istanbul_naive, index=True
    )
    actor = db.Column(
        db.String(64),
        nullable=False,
        default=get_current_actor,
        server_default="admin",
        index=True,
    )
    module = db.Column(db.String(30), nullable=False, index=True)
    action = db.Column(db.String(30), nullable=False, index=True)
    entity_type = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.String(64), nullable=False, index=True)
    summary = db.Column(db.String(255), nullable=False)
    changes_json = db.Column(db.Text, nullable=True)
    request_id = db.Column(db.String(32), nullable=True)

    @property
    def changes(self):
        if not self.changes_json:
            return None
        try:
            return json.loads(self.changes_json)
        except (TypeError, ValueError):
            return None


class SystemNotification(TimestampMixin, db.Model):
    """Ust bar genel bildirim merkezi modeli.

    Stok onay kuyrugundan (`StokBildirim`) bagimsizdir. `key` alani sayesinde
    ayni kaynaktan gelen cok sayida islem (orn. 199 bekleyen stok onayi)
    genel bildirim panelinde tek bir ozet bildirim olarak gosterilir.
    """

    __tablename__ = "system_notification"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), unique=True, nullable=True, index=True)
    category = db.Column(db.String(30), nullable=False, default="system", index=True)
    severity = db.Column(db.String(20), nullable=False, default="info")
    title_key = db.Column(db.String(100), nullable=False)
    message_key = db.Column(db.String(100), nullable=False)
    params_json = db.Column(db.Text, nullable=True)
    link_url = db.Column(db.String(255), nullable=True)
    recipient = db.Column(
        db.String(64), nullable=False, default=get_current_actor, server_default="admin", index=True
    )
    fingerprint = db.Column(db.String(120), nullable=True)
    is_read = db.Column(
        db.Boolean, default=False, server_default=db.text("0"), nullable=False, index=True
    )
    is_active = db.Column(
        db.Boolean, default=True, server_default=db.text("1"), nullable=False, index=True
    )

    @property
    def params(self) -> dict:
        if not self.params_json:
            return {}
        try:
            data = json.loads(self.params_json)
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError):
            return {}


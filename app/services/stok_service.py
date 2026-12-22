from datetime import datetime
from decimal import Decimal, InvalidOperation
from sqlalchemy.orm import joinedload
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import (
    Fis,
    GelecekStok,
    MevcutStok,
    Partner,
    Product,
    StockLedgerEntry,
    StokBildirim,
)
from app.security_context import get_current_actor
from app.services.audit_service import AuditService
from app.services.sequence_service import SequenceService
from app.utils import get_istanbul_naive, istanbul_today, round_qty


def _parse_positive_decimal(value, field_label: str) -> Decimal:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(t("validation.required", field=field_label))
    try:
        raw = str(value).strip().replace(",", ".")
        num = Decimal(raw)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(t("validation.must_be_valid_number", field=field_label))
    if not num.is_finite() or num <= 0:
        raise ValidationError(t("validation.must_be_positive_finite", field=field_label))
    return round_qty(num)


def _parse_optional_nonneg_decimal(value, field_label: str) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        raw = str(value).strip().replace(",", ".")
        num = Decimal(raw)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(t("validation.must_be_valid_number", field=field_label))
    if not num.is_finite() or num < 0:
        raise ValidationError(t("validation.must_not_be_negative", field=field_label))
    return round_qty(num)


def _parse_required_str(value, field_label: str) -> str:
    text = (value or "").strip() if isinstance(value, str) else ""
    if not text:
        raise ValidationError(t("validation.required", field=field_label))
    return text


def _resolve_product_id(kalem: str) -> int | None:
    prod = Product.query.filter_by(name=kalem).first()
    return prod.id if prod else None


class StokService:
    @staticmethod
    def record_ledger(
        movement_type: str,
        cari_kodu: str,
        kalem: str,
        birim: str,
        qty_before: Decimal,
        qty_change: Decimal,
        qty_after: Decimal,
        reference_type: str | None = None,
        reference_id: int | None = None,
        reference_doc_no: str | None = None,
        note: str | None = None,
        product_id: int | None = None,
        entry_date: datetime | None = None,
    ) -> StockLedgerEntry:
        entry = StockLedgerEntry(
            entry_no=SequenceService.next_code("MOV"),
            entry_date=entry_date or get_istanbul_naive(),
            movement_type=movement_type,
            cari_kodu=cari_kodu,
            product_id=product_id if product_id is not None else _resolve_product_id(kalem),
            kalem=kalem,
            birim=birim,
            qty_before=round_qty(qty_before),
            qty_change=round_qty(qty_change),
            qty_after=round_qty(qty_after),
            reference_type=reference_type,
            reference_id=reference_id,
            reference_doc_no=reference_doc_no,
            note=(note or "")[:255] or None,
            actor=get_current_actor(),
        )
        db.session.add(entry)
        return entry

    @staticmethod
    def pending_notifications_query(as_of_date=None):
        bugun = as_of_date or istanbul_today()
        return StokBildirim.query.outerjoin(Fis, StokBildirim.fis_id == Fis.id).filter(
            StokBildirim.durum == "bekliyor",
            db.or_(
                StokBildirim.fis_id.is_(None),
                db.and_(Fis.aktif_mi.is_(True), Fis.tarih <= bugun),
            ),
        )

    @staticmethod
    def process_future_stocks():
        bugun = istanbul_today()
        zamani_gelenler = GelecekStok.query.filter(
            GelecekStok.durum == "bekliyor",
            GelecekStok.teslim_tarihi <= bugun,
        ).all()
        if not zamani_gelenler:
            return

        aktif_bildirimler = StokBildirim.query.filter(
            StokBildirim.durum.in_(["bekliyor", "reddedildi"]),
            StokBildirim.gelecek_stok_id.isnot(None),
        ).all()
        aktif_gelecek_stok_idleri = {b.gelecek_stok_id for b in aktif_bildirimler}

        yeni_bildirimler = []
        for g in zamani_gelenler:
            if g.id not in aktif_gelecek_stok_idleri:
                yeni_bildirimler.append(
                    StokBildirim(
                        tip="ekleme",
                        cari_kodu=g.cari_kodu,
                        product_id=g.product_id or _resolve_product_id(g.kalem),
                        kalem=g.kalem,
                        islem_miktari=round_qty(g.miktar),
                        birim=g.birim,
                        durum="bekliyor",
                        gelecek_stok_id=g.id,
                    )
                )
        if yeni_bildirimler:
            db.session.add_all(yeni_bildirimler)
            db.session.commit()

    @staticmethod
    def approve_notification(bildirim_id: int, note: str | None = None) -> bool:
        bildirim = db.session.get(StokBildirim, bildirim_id)
        if not bildirim:
            raise EntityNotFoundError(t("validation.notif_not_found"))
        if bildirim.durum != "bekliyor":
            return False

        mevcut = MevcutStok.query.filter_by(
            cari_kodu=bildirim.cari_kodu,
            kalem=bildirim.kalem,
            birim=bildirim.birim,
        ).first()

        istenen = round_qty(bildirim.islem_miktari)
        ref_doc = None
        ref_type = "bildirim"
        ref_id = bildirim.id
        if bildirim.fis_id:
            fis = db.session.get(Fis, bildirim.fis_id)
            ref_doc = fis.doc_no if fis else f"FIS-{bildirim.fis_id}"
            ref_type = "fis"
            ref_id = bildirim.fis_id
        elif bildirim.gelecek_stok_id:
            ref_doc = f"GLC-{bildirim.gelecek_stok_id}"
            ref_type = "gelecek_stok"
            ref_id = bildirim.gelecek_stok_id

        clean_note = (note or "").strip()[:255] or None

        if bildirim.tip == "dusum":
            before = round_qty(mevcut.miktar) if mevcut else Decimal("0.0000")
            gercek_dusus = min(before, istenen)
            after = round_qty(max(Decimal("0"), before - gercek_dusus))
            if mevcut:
                mevcut.miktar = after
            else:
                mevcut = MevcutStok(
                    cari_kodu=bildirim.cari_kodu,
                    product_id=bildirim.product_id or _resolve_product_id(bildirim.kalem),
                    kalem=bildirim.kalem,
                    miktar=Decimal("0.0000"),
                    birim=bildirim.birim,
                )
                db.session.add(mevcut)
            bildirim.uygulanan_miktar = gercek_dusus
            auto_note = clean_note
            if gercek_dusus < istenen:
                clamp_msg = f"0'da sabitlendi (istenen: {istenen}, uygulanan: {gercek_dusus})"
                auto_note = f"{clean_note} | {clamp_msg}" if clean_note else clamp_msg
            StokService.record_ledger(
                movement_type="dispatch_out",
                cari_kodu=bildirim.cari_kodu,
                product_id=bildirim.product_id,
                kalem=bildirim.kalem,
                birim=bildirim.birim,
                qty_before=before,
                qty_change=-gercek_dusus,
                qty_after=after,
                reference_type=ref_type,
                reference_id=ref_id,
                reference_doc_no=ref_doc,
                note=auto_note,
            )
            bildirim.note = auto_note
        elif bildirim.tip == "ekleme":
            before = round_qty(mevcut.miktar) if mevcut else Decimal("0.0000")
            after = round_qty(before + istenen)
            if mevcut:
                mevcut.miktar = after
            else:
                mevcut = MevcutStok(
                    cari_kodu=bildirim.cari_kodu,
                    product_id=bildirim.product_id or _resolve_product_id(bildirim.kalem),
                    kalem=bildirim.kalem,
                    miktar=after,
                    birim=bildirim.birim,
                )
                db.session.add(mevcut)
            bildirim.uygulanan_miktar = istenen
            bildirim.note = clean_note
            StokService.record_ledger(
                movement_type="delivery_in",
                cari_kodu=bildirim.cari_kodu,
                product_id=bildirim.product_id,
                kalem=bildirim.kalem,
                birim=bildirim.birim,
                qty_before=before,
                qty_change=istenen,
                qty_after=after,
                reference_type=ref_type,
                reference_id=ref_id,
                reference_doc_no=ref_doc,
                note=clean_note,
            )

        bildirim.durum = "onaylandi"
        bildirim.processed_at = get_istanbul_naive()
        bildirim.processed_by = get_current_actor()

        if bildirim.gelecek_stok_id:
            g_stok = db.session.get(GelecekStok, bildirim.gelecek_stok_id)
            if g_stok:
                g_stok.durum = "teslim_alindi"

        AuditService.log(
            module="stock",
            action="approve",
            entity_type="StokBildirim",
            entity_id=bildirim.id,
            summary=(
                f"Stok bildirimi onaylandı ({'Çıkış' if bildirim.tip == 'dusum' else 'Giriş'}): {bildirim.cari_kodu} - "
                f"{bildirim.kalem} {bildirim.uygulanan_miktar} {bildirim.birim}"
            ),
            changes={
                "tip": bildirim.tip,
                "cari_kodu": bildirim.cari_kodu,
                "islem_miktari": istenen,
                "uygulanan_miktar": bildirim.uygulanan_miktar,
                "reference": ref_doc,
                "note": bildirim.note,
            },
        )
        db.session.commit()
        return True

    @staticmethod
    def reject_notification(bildirim_id: int, note: str | None = None) -> bool:
        bildirim = db.session.get(StokBildirim, bildirim_id)
        if not bildirim:
            raise EntityNotFoundError(t("validation.notif_not_found"))
        if bildirim.durum != "bekliyor":
            return False

        clean_note = (note or "").strip()[:255] or None
        bildirim.durum = "reddedildi"
        bildirim.note = clean_note
        bildirim.processed_at = get_istanbul_naive()
        bildirim.processed_by = get_current_actor()

        AuditService.log(
            module="stock",
            action="reject",
            entity_type="StokBildirim",
            entity_id=bildirim.id,
            summary=(
                f"Stok bildirimi reddedildi ({'Çıkış' if bildirim.tip == 'dusum' else 'Giriş'}): {bildirim.cari_kodu} - "
                f"{bildirim.kalem} {bildirim.islem_miktari} {bildirim.birim}"
            ),
            changes={"note": clean_note, "cari_kodu": bildirim.cari_kodu},
        )
        db.session.commit()
        return True

    @staticmethod
    def _validate_cari(cari_kodu: str) -> str:
        kod = _parse_required_str(cari_kodu, t("validation.field_cari_select"))
        partner = Partner.query.filter_by(firma_kodu=kod, partner_type="cari").first()
        if not partner:
            raise ValidationError(t("validation.cari_not_found"))
        return kod

    @staticmethod
    def add_manual_stock(veri):
        cari_kodu = StokService._validate_cari(veri.get("cari_kodu"))
        kalem = _parse_required_str(veri.get("kalem"), t("validation.field_wood_type"))
        birim = _parse_required_str(veri.get("birim", "Ton"), t("validation.field_unit"))
        miktar = _parse_positive_decimal(veri.get("miktar"), t("validation.field_quantity"))
        min_stok = _parse_optional_nonneg_decimal(
            veri.get("min_stok"), t("sistem.min_stock")
        )
        note = (veri.get("note") or "").strip()[:255] or "Manuel stok girişi"

        product_id = _resolve_product_id(kalem)
        mevcut = MevcutStok.query.filter_by(
            cari_kodu=cari_kodu, kalem=kalem, birim=birim
        ).first()
        before = round_qty(mevcut.miktar) if mevcut else Decimal("0.0000")
        after = round_qty(before + miktar)

        if mevcut:
            mevcut.miktar = after
            if min_stok is not None:
                mevcut.min_stok = min_stok
            if not mevcut.product_id and product_id:
                mevcut.product_id = product_id
        else:
            mevcut = MevcutStok(
                cari_kodu=cari_kodu,
                product_id=product_id,
                kalem=kalem,
                miktar=after,
                birim=birim,
                min_stok=min_stok,
            )
            db.session.add(mevcut)
            db.session.flush()

        StokService.record_ledger(
            movement_type="manual_in",
            cari_kodu=cari_kodu,
            product_id=product_id,
            kalem=kalem,
            birim=birim,
            qty_before=before,
            qty_change=miktar,
            qty_after=after,
            reference_type="mevcut_stok",
            reference_id=mevcut.id,
            reference_doc_no=f"STK-{mevcut.id}",
            note=note,
        )
        AuditService.log(
            module="stock",
            action="create",
            entity_type="MevcutStok",
            entity_id=mevcut.id,
            summary=f"Manuel stok eklendi: {cari_kodu} - {kalem} +{miktar} {birim}",
            changes={"before": before, "change": miktar, "after": after, "note": note},
        )
        db.session.commit()

    @staticmethod
    def add_future_stock(veri):
        cari_kodu = StokService._validate_cari(veri.get("cari_kodu"))
        kalem = _parse_required_str(veri.get("kalem"), t("validation.field_wood_type"))
        birim = _parse_required_str(veri.get("birim", "Ton"), t("validation.field_unit"))
        miktar = _parse_positive_decimal(veri.get("miktar"), t("validation.field_quantity"))
        notes = (veri.get("notes") or "").strip() or None

        teslim_tarihi_str = (veri.get("teslim_tarihi") or "").strip()
        if teslim_tarihi_str:
            try:
                tarih = datetime.strptime(teslim_tarihi_str, "%Y-%m-%d").date()
            except ValueError:
                raise ValidationError(t("validation.invalid_delivery_date"))
        else:
            tarih = istanbul_today()

        kayit = GelecekStok(
            cari_kodu=cari_kodu,
            product_id=_resolve_product_id(kalem),
            kalem=kalem,
            miktar=miktar,
            birim=birim,
            teslim_tarihi=tarih,
            durum="bekliyor",
            notes=notes,
        )
        db.session.add(kayit)
        db.session.flush()

        AuditService.log(
            module="stock",
            action="create",
            entity_type="GelecekStok",
            entity_id=kayit.id,
            summary=f"Gelecek stok kaydı eklendi: {cari_kodu} - {kalem} {miktar} {birim} ({tarih})",
            changes={"teslim_tarihi": tarih, "miktar": miktar, "birim": birim},
        )
        db.session.commit()

    @staticmethod
    def delete_stock(tip: str, stock_id: int):
        if tip == "mevcut":
            kayit = db.session.get(MevcutStok, stock_id)
            if not kayit:
                raise EntityNotFoundError(t("validation.current_stock_not_found"))
            before = round_qty(kayit.miktar)
            if before > 0:
                StokService.record_ledger(
                    movement_type="delete_out",
                    cari_kodu=kayit.cari_kodu,
                    product_id=kayit.product_id,
                    kalem=kayit.kalem,
                    birim=kayit.birim,
                    qty_before=before,
                    qty_change=-before,
                    qty_after=Decimal("0.0000"),
                    reference_type="mevcut_stok",
                    reference_id=kayit.id,
                    reference_doc_no=f"STK-{kayit.id}",
                    note="Stok kartı silindi",
                )
            AuditService.log(
                module="stock",
                action="delete",
                entity_type="MevcutStok",
                entity_id=kayit.id,
                summary=f"Mevcut stok silindi: {kayit.cari_kodu} - {kayit.kalem} ({before} {kayit.birim})",
            )
        elif tip == "gelecek":
            kayit = db.session.get(GelecekStok, stock_id)
            if not kayit:
                raise EntityNotFoundError(t("validation.future_stock_not_found"))
            StokBildirim.query.filter(
                StokBildirim.gelecek_stok_id == kayit.id,
                StokBildirim.durum.in_(["bekliyor", "reddedildi"]),
            ).delete(synchronize_session=False)
            StokBildirim.query.filter(
                StokBildirim.gelecek_stok_id == kayit.id,
                StokBildirim.durum == "onaylandi",
            ).update({"gelecek_stok_id": None}, synchronize_session=False)
            AuditService.log(
                module="stock",
                action="delete",
                entity_type="GelecekStok",
                entity_id=kayit.id,
                summary=f"Gelecek stok kaydı silindi: {kayit.cari_kodu} - {kayit.kalem} ({kayit.miktar} {kayit.birim})",
            )
        else:
            raise ValidationError(t("validation.invalid_stock_type"))

        db.session.delete(kayit)
        db.session.commit()

    @staticmethod
    def update_stock(tip: str, stock_id: int, veri):
        if tip not in ("mevcut", "gelecek"):
            raise ValidationError(t("validation.invalid_stock_type"))

        cari_kodu = StokService._validate_cari(veri.get("cari_kodu"))
        kalem = _parse_required_str(veri.get("kalem"), t("validation.field_wood_type"))
        birim = _parse_required_str(veri.get("birim", "Ton"), t("validation.field_unit"))
        miktar = _parse_positive_decimal(veri.get("miktar"), t("validation.field_quantity"))

        if tip == "mevcut":
            kayit = db.session.get(MevcutStok, stock_id)
            if not kayit:
                raise EntityNotFoundError(t("validation.current_stock_not_found"))
            cakisan = MevcutStok.query.filter(
                MevcutStok.cari_kodu == cari_kodu,
                MevcutStok.kalem == kalem,
                MevcutStok.birim == birim,
                MevcutStok.id != stock_id,
            ).first()
            if cakisan:
                raise ValidationError(t("validation.duplicate_current_stock"))

            min_stok = _parse_optional_nonneg_decimal(
                veri.get("min_stok"), t("sistem.min_stock")
            )
            before = round_qty(kayit.miktar)
            old_state = {
                "cari_kodu": kayit.cari_kodu,
                "kalem": kayit.kalem,
                "miktar": before,
                "birim": kayit.birim,
                "min_stok": kayit.min_stok,
            }

            kayit.cari_kodu = cari_kodu
            kayit.product_id = _resolve_product_id(kalem)
            kayit.kalem = kalem
            kayit.miktar = miktar
            kayit.birim = birim
            if "min_stok" in veri:
                kayit.min_stok = min_stok

            if before != miktar:
                StokService.record_ledger(
                    movement_type="adjustment",
                    cari_kodu=cari_kodu,
                    product_id=kayit.product_id,
                    kalem=kalem,
                    birim=birim,
                    qty_before=before,
                    qty_change=round_qty(miktar - before),
                    qty_after=miktar,
                    reference_type="mevcut_stok",
                    reference_id=kayit.id,
                    reference_doc_no=f"STK-{kayit.id}",
                    note="Manuel stok düzenleme",
                )
            AuditService.log(
                module="stock",
                action="update",
                entity_type="MevcutStok",
                entity_id=kayit.id,
                summary=f"Mevcut stok güncellendi: {cari_kodu} - {kalem} ({before} → {miktar} {birim})",
                changes={"old": old_state, "new": {"cari_kodu": cari_kodu, "kalem": kalem, "miktar": miktar, "birim": birim, "min_stok": kayit.min_stok}},
            )
            db.session.commit()
            return

        kayit = db.session.get(GelecekStok, stock_id)
        if not kayit:
            raise EntityNotFoundError(t("validation.future_stock_not_found"))
        kayit.cari_kodu = cari_kodu
        kayit.product_id = _resolve_product_id(kalem)
        kayit.kalem = kalem
        kayit.miktar = miktar
        kayit.birim = birim
        if "notes" in veri:
            kayit.notes = (veri.get("notes") or "").strip() or None

        teslim_tarihi_str = (veri.get("teslim_tarihi") or "").strip()
        if teslim_tarihi_str:
            try:
                kayit.teslim_tarihi = datetime.strptime(teslim_tarihi_str, "%Y-%m-%d").date()
            except ValueError:
                raise ValidationError(t("validation.invalid_delivery_date"))

        bildirim = StokBildirim.query.filter(
            StokBildirim.gelecek_stok_id == kayit.id,
            StokBildirim.durum.in_(["bekliyor", "reddedildi"]),
        ).first()
        if bildirim:
            if kayit.teslim_tarihi > istanbul_today():
                db.session.delete(bildirim)
            else:
                if bildirim.durum == "reddedildi":
                    bildirim.durum = "bekliyor"
                bildirim.cari_kodu = kayit.cari_kodu
                bildirim.product_id = kayit.product_id
                bildirim.kalem = kayit.kalem
                bildirim.islem_miktari = kayit.miktar
                bildirim.birim = kayit.birim

        AuditService.log(
            module="stock",
            action="update",
            entity_type="GelecekStok",
            entity_id=kayit.id,
            summary=f"Gelecek stok güncellendi: {cari_kodu} - {kalem} {miktar} {birim} ({kayit.teslim_tarihi})",
        )
        db.session.commit()

    @staticmethod
    def query_ledger(
        cari_kodu: str = "",
        movement_type: str = "",
        search: str = "",
        page: int = 1,
        per_page: int = 25,
    ):
        q = StockLedgerEntry.query.options(joinedload(StockLedgerEntry.cari))
        if cari_kodu:
            q = q.filter(StockLedgerEntry.cari_kodu == cari_kodu)
        if movement_type:
            q = q.filter(StockLedgerEntry.movement_type == movement_type)
        if search:
            like = f"%{search.strip()}%"
            q = q.filter(
                db.or_(
                    StockLedgerEntry.entry_no.ilike(like),
                    StockLedgerEntry.kalem.ilike(like),
                    StockLedgerEntry.reference_doc_no.ilike(like),
                    StockLedgerEntry.note.ilike(like),
                    StockLedgerEntry.cari_kodu.ilike(like),
                )
            )
        return q.order_by(StockLedgerEntry.entry_date.desc(), StockLedgerEntry.id.desc()).paginate(
            page=max(1, page), per_page=max(1, min(per_page, 100)), error_out=False
        )

    @staticmethod
    def query_processed_notifications(page: int = 1, per_page: int = 20):
        return (
            StokBildirim.query.options(joinedload(StokBildirim.cari))
            .filter(StokBildirim.durum.in_(["onaylandi", "reddedildi"]))
            .order_by(StokBildirim.processed_at.desc(), StokBildirim.id.desc())
            .paginate(page=max(1, page), per_page=max(1, min(per_page, 100)), error_out=False)
        )

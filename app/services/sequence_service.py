from app.extensions import db
from app.models import DocumentSequence, Fis, Partner, Product, StockLedgerEntry
from app.utils import get_istanbul_naive, istanbul_today


def _series_defaults(series_key: str) -> tuple[str, int, str]:
    """(prefix, padding, aciklama) degerlerini dondurur."""
    year = istanbul_today().year
    mapping = {
        "CARI": ("C-", 3, "Tedarikçi / Kooperatif cari kart kodları"),
        "FABRIKA": ("F-", 3, "Müşteri / Fabrika kart kodları"),
        "URUN": ("MAT-", 3, "Malzeme / Ürün anaveri kodları"),
        f"FIS-{year}": (f"SVK-{year}-", 4, f"{year} yılı sevkiyat fiş numaraları"),
        f"MOV-{year}": (f"MOV-{year}-", 4, f"{year} yılı stok hareket defter numaraları"),
    }
    if series_key in mapping:
        return mapping[series_key]
    return (f"{series_key}-", 4, f"{series_key} numara serisi")


def _detect_existing_max(series_key: str, prefix: str) -> int:
    """Ilk olusturmada mevcut tablolardaki en yuksek numarayi bulup seriyi senkronize eder."""
    max_num = 0
    values = []

    if series_key == "CARI":
        values = [r[0] for r in db.session.query(Partner.firma_kodu).filter_by(partner_type="cari").all()]
    elif series_key == "FABRIKA":
        values = [r[0] for r in db.session.query(Partner.firma_kodu).filter_by(partner_type="fabrika").all()]
    elif series_key == "URUN":
        values = [r[0] for r in db.session.query(Product.code).all()]
    elif series_key.startswith("FIS-"):
        values = [r[0] for r in db.session.query(Fis.doc_no).all()]
    elif series_key.startswith("MOV-"):
        values = [r[0] for r in db.session.query(StockLedgerEntry.entry_no).all()]

    for val in values:
        if val and val.startswith(prefix):
            tail = val[len(prefix):]
            if tail.isdigit():
                num = int(tail)
                if num > max_num:
                    max_num = num
    return max_num


class SequenceService:
    """Monotonik ERP numara serisi uretici (SAP SNRO / ERPNext Naming Series mantigi).

    Silinen veya arsivlenen kayitlarin kodlari asla yeniden verilmez.
    """

    @staticmethod
    def resolve_key(base_key: str) -> str:
        if base_key in ("FIS", "MOV"):
            return f"{base_key}-{istanbul_today().year}"
        return base_key

    @staticmethod
    def get_or_create(base_key: str) -> DocumentSequence:
        series_key = SequenceService.resolve_key(base_key)
        seq = db.session.get(DocumentSequence, series_key)
        prefix, padding, desc = _series_defaults(series_key)
        existing_max = _detect_existing_max(series_key, prefix)

        if not seq:
            seq = DocumentSequence(
                series_key=series_key,
                prefix=prefix,
                last_number=existing_max,
                padding=padding,
                description=desc,
                updated_at=get_istanbul_naive(),
            )
            db.session.add(seq)
            db.session.flush()
        elif existing_max > seq.last_number:
            # Disaridan veya demo yuklemesinden eklenmis kayitlar varsa cakismayi onle.
            seq.last_number = existing_max
            seq.updated_at = get_istanbul_naive()
            db.session.flush()

        return seq

    @staticmethod
    def next_code(base_key: str) -> str:
        seq = SequenceService.get_or_create(base_key)
        seq.last_number += 1
        seq.updated_at = get_istanbul_naive()
        db.session.flush()
        return f"{seq.prefix}{seq.last_number:0{seq.padding}d}"

    @staticmethod
    def ensure_core_sequences() -> None:
        for key in ("CARI", "FABRIKA", "URUN", "FIS", "MOV"):
            SequenceService.get_or_create(key)
        db.session.commit()

    @staticmethod
    def list_sequences() -> list[DocumentSequence]:
        SequenceService.ensure_core_sequences()
        return DocumentSequence.query.order_by(DocumentSequence.series_key.asc()).all()

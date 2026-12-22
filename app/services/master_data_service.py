from decimal import Decimal, InvalidOperation
from app.constants import BIRIMLER, CAPLER, DEFAULT_PRODUCT_SEEDS
from app.exceptions import EntityNotFoundError, ValidationError
from app.extensions import db
from app.i18n import t
from app.models import DimensionOption, Product
from app.services.audit_service import AuditService
from app.services.sequence_service import SequenceService
from app.utils import round_money, round_qty


def _parse_optional_decimal(value, field_label: str, allow_none: bool = True, money: bool = False):
    raw = str(value).strip().replace(",", ".") if value is not None else ""
    if not raw:
        return None if allow_none else Decimal("0")
    try:
        dec = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValidationError(t("validation.must_be_valid_number", field=field_label))
    if not dec.is_finite():
        raise ValidationError(t("validation.must_be_finite_number", field=field_label))
    if dec < 0:
        raise ValidationError(t("validation.must_not_be_negative", field=field_label))
    return round_money(dec) if money else round_qty(dec)


class MasterDataService:
    """Malzeme anaverisi (urunler, caplar, birimler) yonetimi."""

    @staticmethod
    def ensure_defaults() -> None:
        changed = False
        if Product.query.count() == 0:
            for item in DEFAULT_PRODUCT_SEEDS:
                code = SequenceService.next_code("URUN")
                db.session.add(
                    Product(
                        code=code,
                        name=item["name"],
                        category=item["category"],
                        default_unit=item["default_unit"],
                        default_price=Decimal(item["default_price"]),
                        min_stock_level=Decimal(item["min_stock_level"]),
                        is_active=True,
                    )
                )
            changed = True

        if DimensionOption.query.filter_by(group_type="cap").count() == 0:
            for idx, cap in enumerate(CAPLER, start=1):
                db.session.add(
                    DimensionOption(group_type="cap", name=cap, sort_order=idx, is_active=True)
                )
            changed = True

        if DimensionOption.query.filter_by(group_type="birim").count() == 0:
            for idx, birim in enumerate(BIRIMLER, start=1):
                db.session.add(
                    DimensionOption(group_type="birim", name=birim, sort_order=idx, is_active=True)
                )
            changed = True

        if changed:
            db.session.commit()

    @staticmethod
    def get_active_products() -> list[Product]:
        rows = (
            Product.query.filter_by(is_active=True)
            .order_by(Product.category.asc(), Product.name.asc())
            .all()
        )
        return rows

    @staticmethod
    def get_active_product_names() -> list[str]:
        rows = Product.query.filter_by(is_active=True).order_by(Product.id.asc()).all()
        if rows:
            return [r.name for r in rows]
        return [item["name"] for item in DEFAULT_PRODUCT_SEEDS]

    @staticmethod
    def get_product_defaults_map() -> dict:
        rows = Product.query.filter_by(is_active=True).all()
        return {
            r.name: {
                "code": r.code,
                "category": r.category,
                "default_unit": r.default_unit,
                "default_price": float(r.default_price) if r.default_price is not None else None,
                "min_stock_level": float(r.min_stock_level),
            }
            for r in rows
        }

    @staticmethod
    def get_active_options(group_type: str) -> list[str]:
        rows = (
            DimensionOption.query.filter_by(group_type=group_type, is_active=True)
            .order_by(DimensionOption.sort_order.asc(), DimensionOption.id.asc())
            .all()
        )
        if rows:
            return [r.name for r in rows]
        return list(CAPLER if group_type == "cap" else BIRIMLER)

    @staticmethod
    def get_product_by_name(name: str | None) -> Product | None:
        if not name:
            return None
        return Product.query.filter_by(name=name.strip()).first()

    @staticmethod
    def create_product(data) -> Product:
        name = (data.get("name") or "").strip()
        if not name:
            raise ValidationError(t("validation.required", field=t("sistem.product_name")))
        if Product.query.filter_by(name=name).first():
            raise ValidationError(t("validation.duplicate_product", name=name))

        category = (data.get("category") or "Odun / Tomruk").strip() or "Odun / Tomruk"
        default_unit = (data.get("default_unit") or "Ton").strip() or "Ton"
        default_price = _parse_optional_decimal(
            data.get("default_price"), t("sistem.default_price"), allow_none=True, money=True
        )
        min_stock = _parse_optional_decimal(
            data.get("min_stock_level"), t("sistem.min_stock"), allow_none=False, money=False
        )
        description = (data.get("description") or "").strip()[:255] or None

        code = SequenceService.next_code("URUN")
        prod = Product(
            code=code,
            name=name,
            category=category,
            default_unit=default_unit,
            default_price=default_price,
            min_stock_level=min_stock,
            description=description,
            is_active=True,
        )
        db.session.add(prod)
        db.session.flush()
        AuditService.log(
            module="master_data",
            action="create",
            entity_type="Product",
            entity_id=prod.code,
            summary=f"Yeni malzeme eklendi: {prod.name} ({prod.code})",
            changes={"category": category, "default_unit": default_unit, "min_stock_level": min_stock},
        )
        db.session.commit()
        return prod

    @staticmethod
    def update_product(product_id: int, data) -> Product:
        prod = db.session.get(Product, product_id)
        if not prod:
            raise EntityNotFoundError(t("validation.product_not_found"))

        name = (data.get("name") or "").strip()
        if not name:
            raise ValidationError(t("validation.required", field=t("sistem.product_name")))
        clash = Product.query.filter(Product.name == name, Product.id != prod.id).first()
        if clash:
            raise ValidationError(t("validation.duplicate_product", name=name))

        old = {
            "name": prod.name,
            "category": prod.category,
            "default_unit": prod.default_unit,
            "default_price": prod.default_price,
            "min_stock_level": prod.min_stock_level,
        }
        prod.name = name
        prod.category = (data.get("category") or prod.category).strip() or "Odun / Tomruk"
        prod.default_unit = (data.get("default_unit") or prod.default_unit).strip() or "Ton"
        prod.default_price = _parse_optional_decimal(
            data.get("default_price"), t("sistem.default_price"), allow_none=True, money=True
        )
        prod.min_stock_level = _parse_optional_decimal(
            data.get("min_stock_level"), t("sistem.min_stock"), allow_none=False, money=False
        )
        prod.description = (data.get("description") or "").strip()[:255] or None

        new = {
            "name": prod.name,
            "category": prod.category,
            "default_unit": prod.default_unit,
            "default_price": prod.default_price,
            "min_stock_level": prod.min_stock_level,
        }
        diff = {k: {"old": old[k], "new": new[k]} for k in old if old[k] != new[k]}
        AuditService.log(
            module="master_data",
            action="update",
            entity_type="Product",
            entity_id=prod.code,
            summary=f"Malzeme güncellendi: {prod.name} ({prod.code})",
            changes=diff or None,
        )
        db.session.commit()
        return prod

    @staticmethod
    def toggle_product_status(product_id: int) -> Product:
        prod = db.session.get(Product, product_id)
        if not prod:
            raise EntityNotFoundError(t("validation.product_not_found"))
        prod.is_active = not prod.is_active
        action = "restore" if prod.is_active else "archive"
        summary = (
            f"Malzeme geri alındı: {prod.name} ({prod.code})"
            if prod.is_active
            else f"Malzeme arşivlendi: {prod.name} ({prod.code})"
        )
        AuditService.log(
            module="master_data",
            action=action,
            entity_type="Product",
            entity_id=prod.code,
            summary=summary,
        )
        db.session.commit()
        return prod

    @staticmethod
    def create_option(group_type: str, name: str) -> DimensionOption:
        if group_type not in ("cap", "birim"):
            raise ValidationError(t("validation.invalid_option_group"))
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError(t("validation.required", field=t("sistem.option_name")))

        existing = DimensionOption.query.filter_by(group_type=group_type, name=clean_name).first()
        if existing:
            if not existing.is_active:
                existing.is_active = True
                AuditService.log(
                    module="master_data",
                    action="restore",
                    entity_type="DimensionOption",
                    entity_id=f"{group_type}:{existing.id}",
                    summary=f"Seçenek geri alındı: {clean_name} ({group_type})",
                )
                db.session.commit()
                return existing
            raise ValidationError(t("validation.duplicate_option", name=clean_name))

        max_order = (
            db.session.query(db.func.max(DimensionOption.sort_order))
            .filter_by(group_type=group_type)
            .scalar()
            or 0
        )
        opt = DimensionOption(
            group_type=group_type, name=clean_name, sort_order=max_order + 1, is_active=True
        )
        db.session.add(opt)
        db.session.flush()
        AuditService.log(
            module="master_data",
            action="create",
            entity_type="DimensionOption",
            entity_id=f"{group_type}:{opt.id}",
            summary=f"Yeni seçenek eklendi: {clean_name} ({group_type})",
        )
        db.session.commit()
        return opt

    @staticmethod
    def toggle_option(option_id: int) -> DimensionOption:
        opt = db.session.get(DimensionOption, option_id)
        if not opt:
            raise EntityNotFoundError(t("validation.option_not_found"))
        opt.is_active = not opt.is_active
        AuditService.log(
            module="master_data",
            action="restore" if opt.is_active else "archive",
            entity_type="DimensionOption",
            entity_id=f"{opt.group_type}:{opt.id}",
            summary=(
                f"Seçenek geri alındı: {opt.name} ({opt.group_type})"
                if opt.is_active
                else f"Seçenek arşivlendi: {opt.name} ({opt.group_type})"
            ),
        )
        db.session.commit()
        return opt

class DomainError(Exception):
    """Tüm alan (domain) hataları için temel sınıf."""


class EntityNotFoundError(DomainError):
    """İstenen kayıt veritabanında bulunamadığında fırlatılır."""


class ValidationError(DomainError):
    """Kullanıcı/istemci girdisi iş kurallarına uymadığında fırlatılır."""


class DuplicateReceiptError(DomainError):
    """Aynı sevk yeri fiş numarası zaten kayıtlıysa açık kullanıcı onayı istemek için fırlatılır."""

    def __init__(self, message: str, existing: dict | None = None):
        super().__init__(message)
        self.existing = existing or {}

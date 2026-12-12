class DomainError(Exception):
    """Tüm alan (domain) hataları için temel sınıf."""


class EntityNotFoundError(DomainError):
    """İstenen kayıt veritabanında bulunamadığında fırlatılır."""


class ValidationError(DomainError):
    """Kullanıcı/istemci girdisi iş kurallarına uymadığında fırlatılır."""

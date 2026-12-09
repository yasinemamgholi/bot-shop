class DomainError(Exception):
    """Base class for expected business-rule violations (never a bug).

    `fa` is an optional Persian message that is safe to show to the user as is.
    """

    def __init__(self, message: str = "", *, fa: str | None = None) -> None:
        super().__init__(message or fa or "")
        self.fa = fa


class PermissionDenied(DomainError):
    pass


class NotFound(DomainError):
    pass


class Conflict(DomainError):
    pass


class LimitReached(DomainError):
    pass


class InvalidInput(DomainError):
    """User-supplied value failed validation. Always carries a Persian `fa` message."""

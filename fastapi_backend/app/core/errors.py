"""Domain errors. Services raise these; routers translate them to HTTP status codes."""


class DomainError(Exception):
    """Base class for errors that describe a broken business rule, not a bug."""


class NotFoundError(DomainError):
    pass


class ConflictError(DomainError):
    pass

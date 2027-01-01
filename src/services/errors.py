class RepositoryError(Exception):
    """Base class for expected, user-facing failures from the repository layer."""


class ValidationError(RepositoryError):
    """The supplied input is invalid (bad date, amount, kind, reference or format)."""


class NotFoundError(RepositoryError):
    """A record addressed by id or username does not exist."""


class ConflictError(RepositoryError):
    """The operation conflicts with existing data or a protected resource."""

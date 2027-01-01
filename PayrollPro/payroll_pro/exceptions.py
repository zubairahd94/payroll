"""Domain exceptions for Payroll Pro."""


class PayrollProError(Exception):
    """Base exception for all application errors."""


class ValidationError(PayrollProError):
    """Raised when user input fails validation rules."""


class AuthenticationError(PayrollProError):
    """Raised when authentication fails."""


class AccountLockedError(AuthenticationError):
    """Raised when attempting to log in to a temporarily locked account."""


class AuthorizationError(PayrollProError):
    """Raised when a user lacks permission for an operation."""


class ConflictError(PayrollProError):
    """Raised when a uniqueness or state conflict occurs."""


class NotFoundError(PayrollProError):
    """Raised when a requested entity does not exist."""


class LastAdminProtectionError(PayrollProError):
    """Raised when an operation would remove the last active administrator."""


class DatabaseError(PayrollProError):
    """Raised on database connectivity or integrity errors."""


class BackupRestoreError(PayrollProError):
    """Raised when a backup or restore operation fails validation or execution."""

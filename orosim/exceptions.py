class OROSIMError(Exception):
    """Base exception for all OROSIM errors."""


class ValidationError(OROSIMError):
    """Raised when input validation fails."""

    def __init__(self, field: str, value, reason: str):
        self.field = field
        self.value = value
        self.reason = reason
        super().__init__(f"Validation failed for '{field}': {reason} (got {value!r})")


class SimulationError(OROSIMError):
    """Raised when a simulation produces invalid or divergent results."""

    def __init__(self, message: str, context: dict | None = None):
        self.context = context or {}
        super().__init__(message)


class TerrainError(ValidationError):
    """Raised for unknown terrain types."""


class DeliveryProfileError(ValidationError):
    """Raised for unknown delivery profile types."""


class ResourceLimitError(OROSIMError):
    """Raised when resource limits are exceeded."""

    def __init__(self, resource: str, requested: int, maximum: int):
        self.resource = resource
        self.requested = requested
        self.maximum = maximum
        super().__init__(
            f"Resource limit exceeded for '{resource}': "
            f"requested {requested:,}, maximum {maximum:,}"
        )

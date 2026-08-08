"""Custom exception hierarchy for SignalFlow API.

These map to structured HTTP responses via the global exception handler in main.py.
"""


class AppError(Exception):
    """Base exception for all application errors.

    Raise sites can override the class-level ``detail`` for this specific
    error (``raise NotFoundError("Project not found.")``) and attach
    structured debugging context via kwargs (``resource="project", id=42``).
    Context is logged server-side by the global handler in main.py — it is
    NOT included in the HTTP response, since it may contain internal detail
    not meant for the client.
    """

    status_code: int = 500
    detail: str = "Internal server error"

    def __init__(self, detail: str | None = None, **context: object) -> None:
        if detail is not None:
            self.detail = detail
        self.context = context
        super().__init__(self.detail)


class NotFoundError(AppError):
    status_code = 404
    detail = "Resource not found."


class ForbiddenError(AppError):
    status_code = 403
    detail = "You do not have access to this resource."


class ConflictError(AppError):
    status_code = 409
    detail = "Resource already exists."


class AuthenticationError(AppError):
    status_code = 401
    detail = "Authentication required."


class BusinessRuleError(AppError):
    """For state machine violations like invalid opportunity transitions."""

    status_code = 422
    detail = "Operation violates a business rule."


class RateLimitError(AppError):
    status_code = 429
    detail = "Too many requests."


class ValidationError(AppError):
    status_code = 422
    detail = "Validation error."


class LLMConfigError(AppError, RuntimeError):
    """Raised when no LLM provider can serve a request.

    Used instead of silently returning synthetic/empty data when every real
    provider failed and template fallback is not explicitly enabled.

    Inherits from ``RuntimeError`` as well as ``AppError`` so the many call
    sites that ``except RuntimeError`` around LLM calls (e.g. the reply draft
    route, ``_ensure_llm_ready``) keep their LLM-specific handling instead of
    letting a config failure fall through as an unhandled 500.
    """

    status_code = 503
    detail = "No LLM provider could complete the request. Configure an LLM API key or enable template fallback."


# Backwards-compatible alias for any external consumers
AppException = AppError

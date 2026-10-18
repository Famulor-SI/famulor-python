"""Python client for the Famulor API v1 (https://app.famulor.io/api/v1)."""

from ._base import DEFAULT_BASE_URL
from ._client import AsyncFamulor, Famulor
from ._errors import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    ConflictError,
    FamulorError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    UnprocessableEntityError,
)
from ._version import __version__
from .webhooks import verify_signature

__all__ = [
    "Famulor",
    "AsyncFamulor",
    "DEFAULT_BASE_URL",
    "FamulorError",
    "APIConnectionError",
    "APITimeoutError",
    "APIStatusError",
    "BadRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
    "NotFoundError",
    "ConflictError",
    "UnprocessableEntityError",
    "RateLimitError",
    "InternalServerError",
    "verify_signature",
    "__version__",
]

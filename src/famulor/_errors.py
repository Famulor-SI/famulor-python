"""Exceptions raised by the Famulor client."""

from __future__ import annotations

from typing import Any, Optional

import httpx

__all__ = [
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
]


class FamulorError(Exception):
    """Base class for every error raised by this package."""


class APIConnectionError(FamulorError):
    """The request never produced an HTTP response (DNS, TLS, connection reset...)."""

    def __init__(self, message: str = "Connection error.", *, request: Optional[httpx.Request] = None) -> None:
        super().__init__(message)
        self.request = request


class APITimeoutError(APIConnectionError):
    """The request timed out."""

    def __init__(self, *, request: Optional[httpx.Request] = None) -> None:
        super().__init__("Request timed out.", request=request)


class APIStatusError(FamulorError):
    """The API answered with a non-2xx status.

    Attributes:
        status_code: HTTP status code.
        code: Stable Famulor error code such as ``invalid_request`` or ``rate_limited``.
        message: Human readable message from the API.
        body: Parsed JSON body (or raw text) of the error response.
    """

    def __init__(
        self,
        message: str,
        *,
        response: httpx.Response,
        code: Optional[str] = None,
        body: Any = None,
    ) -> None:
        super().__init__(f"{response.status_code} {code or 'error'}: {message}")
        self.message = message
        self.code = code
        self.body = body
        self.response = response
        self.status_code = response.status_code
        self.request_id = response.headers.get("x-request-id") or response.headers.get("x-vercel-id")


class BadRequestError(APIStatusError):
    """400 – invalid request body or parameters."""


class AuthenticationError(APIStatusError):
    """401 – missing, invalid, expired or revoked credential."""


class PermissionDeniedError(APIStatusError):
    """403 – scope, role or plan does not allow the action (incl. ``api_access_required``)."""


class NotFoundError(APIStatusError):
    """404 – resource not found or not visible to this workspace."""


class ConflictError(APIStatusError):
    """409 – the resource is in a conflicting state."""


class UnprocessableEntityError(APIStatusError):
    """422 – validation failed."""


class RateLimitError(APIStatusError):
    """429 – too many requests. ``retry_after`` holds the server's delay in seconds, if sent."""

    def __init__(self, message: str, *, response: httpx.Response, code: Optional[str] = None, body: Any = None) -> None:
        super().__init__(message, response=response, code=code, body=body)
        self.retry_after = _parse_retry_after(response.headers.get("retry-after"))


class InternalServerError(APIStatusError):
    """5xx – unexpected server error or temporary unavailability."""


def _parse_retry_after(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        import datetime as _dt
        from email.utils import parsedate_to_datetime

        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=_dt.timezone.utc)
        return max(0.0, (when - _dt.datetime.now(_dt.timezone.utc)).total_seconds())


_STATUS_MAP = {
    400: BadRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    409: ConflictError,
    422: UnprocessableEntityError,
    429: RateLimitError,
}


def error_from_response(response: httpx.Response) -> APIStatusError:
    body: Any
    try:
        body = response.json()
    except ValueError:
        body = response.text
    code: Optional[str] = None
    message = response.reason_phrase or "Request failed"
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            code = err.get("code") if isinstance(err.get("code"), str) else None
            if isinstance(err.get("message"), str):
                message = err["message"]
        elif isinstance(err, str):
            message = err
        elif isinstance(body.get("message"), str):
            message = body["message"]
    elif isinstance(body, str) and body.strip():
        message = body.strip()[:500]
    cls = _STATUS_MAP.get(response.status_code)
    if cls is None:
        cls = InternalServerError if response.status_code >= 500 else APIStatusError
    return cls(message, response=response, code=code, body=body)

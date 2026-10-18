"""Shared configuration, URL handling and retry policy."""

from __future__ import annotations

import os
import random
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Union
from urllib.parse import quote

import httpx

from ._version import __version__

DEFAULT_BASE_URL = "https://app.famulor.io/api/v1"
DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_RETRIES = 2
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
RETRYABLE_STATUS = frozenset({429, 502, 503, 504})

Params = Mapping[str, Any]


def normalize_base_url(base_url: Optional[str]) -> str:
    """Accept ``https://app.example.com/api/v1``, ``https://app.example.com`` or ``app.example.com``."""
    url = (base_url or os.environ.get("FAMULOR_BASE_URL") or DEFAULT_BASE_URL).strip()
    if not url:
        url = DEFAULT_BASE_URL
    if "://" not in url:
        url = "https://" + url
    if url.startswith("http://") and not _is_loopback(url):
        raise ValueError("base_url must use https:// (http is only allowed for localhost).")
    url = url.rstrip("/")
    if not url.endswith("/api/v1"):
        url += "/api/v1"
    return url


def _is_loopback(url: str) -> bool:
    host = httpx.URL(url).host
    return host in {"localhost", "127.0.0.1", "::1"}


def resolve_api_key(api_key: Optional[str]) -> str:
    key = api_key if api_key is not None else os.environ.get("FAMULOR_API_KEY")
    if not key or not key.strip():
        raise ValueError(
            "No Famulor credential. Pass api_key=... (a workspace key 'fam_...' or an OAuth access "
            "token 'fam_at_...') or set FAMULOR_API_KEY."
        )
    return key.strip()


def path_segment(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("An id is required.")
    return quote(value.strip(), safe="")


def clean_params(params: Optional[Params]) -> Optional[Dict[str, Any]]:
    if not params:
        return None
    out: Dict[str, Any] = {}
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, bool):
            out[k] = "true" if v else "false"
        else:
            out[k] = v
    return out or None


def drop_none(body: Mapping[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in body.items() if v is not None}


@dataclass
class ClientOptions:
    api_key: str
    base_url: str
    timeout: Union[float, httpx.Timeout]
    max_retries: int
    default_headers: Dict[str, str]

    def headers(self) -> Dict[str, str]:
        h = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "User-Agent": f"famulor-python/{__version__}",
        }
        h.update(self.default_headers)
        return h


def should_retry(method: str, attempt: int, max_retries: int, status: Optional[int]) -> bool:
    """Retry policy (mirrors the TypeScript SDK): only reads are repeated; writes are never retried."""
    if attempt >= max_retries or method.upper() not in IDEMPOTENT_METHODS:
        return False
    return status is None or status in RETRYABLE_STATUS


def retry_delay(attempt: int, retry_after: Optional[float]) -> float:
    if retry_after is not None:
        return min(retry_after, 60.0) + random.uniform(0, 0.25)
    return min(0.5 * float(2**attempt), 8.0) + random.uniform(0, 0.25)


def parse_retry_after(response: httpx.Response) -> Optional[float]:
    from ._errors import _parse_retry_after

    value: Optional[float] = _parse_retry_after(response.headers.get("retry-after"))
    return value


def unwrap(payload: Any) -> Any:
    """Return ``payload['data']`` for the standard ``{data, meta}`` envelope."""
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def extract_transcript(call: Mapping[str, Any]) -> List[Dict[str, str]]:
    """Normalize a call's transcript to ``[{"role": ..., "text": ...}]``."""
    turns: List[Dict[str, str]] = []
    display = call.get("transcript_display")
    if isinstance(display, list) and display:
        for item in display:
            if isinstance(item, dict) and item.get("kind") in (None, "message") and item.get("text"):
                turns.append({"role": str(item.get("role") or "unknown"), "text": str(item["text"])})
        if turns:
            return turns
    raw = call.get("transcript")
    if isinstance(raw, dict):
        raw = raw.get("items")
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                text = item.get("content", item.get("text"))
                if isinstance(text, list):
                    text = " ".join(str(t) for t in text)
                if text:
                    turns.append({"role": str(item.get("role") or "unknown"), "text": str(text)})
    if not turns and isinstance(call.get("structured_transcript"), str) and call["structured_transcript"].strip():
        for line in call["structured_transcript"].splitlines():
            role, sep, text = line.partition(":")
            if sep and text.strip():
                turns.append({"role": role.strip().lower(), "text": text.strip()})
            elif line.strip():
                turns.append({"role": "unknown", "text": line.strip()})
    return turns

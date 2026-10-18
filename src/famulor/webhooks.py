"""Verify signed Famulor webhooks (booking and variable webhooks).

Signed deliveries carry ``X-Famulor-Signature: sha256=<hex>`` – an HMAC-SHA256 of the
**raw** request body with the secret shown once when the webhook URL was saved.
Post-call webhooks are not signed.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Optional, Union


def verify_signature(raw_body: Union[bytes, str], signature_header: Optional[str], secret: str) -> bool:
    """Return True when ``signature_header`` matches the HMAC of ``raw_body``. Constant-time."""
    if not signature_header or not secret:
        return False
    body = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature_header.strip().encode())

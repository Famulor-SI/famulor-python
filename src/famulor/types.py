"""Typed shapes of the most common Famulor API v1 payloads.

The API returns more fields than listed here; every TypedDict is ``total=False``
so unknown or missing keys never break your code.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, TypedDict

CallStatus = Literal["queued", "ringing", "in_progress", "completed", "failed", "no_answer", "busy"]
CallDirection = Literal["inbound", "outbound", "web"]
CampaignStatus = Literal["draft", "scheduled", "running", "paused", "completed", "archived"]


class Pagination(TypedDict, total=False):
    limit: int
    offset: int
    total: int


class Meta(TypedDict, total=False):
    pagination: Pagination


class Assistant(TypedDict, total=False):
    id: str
    name: str
    tags: List[str]
    is_active: bool
    mode: str
    first_message: Optional[str]
    outbound_phone_number_id: Optional[str]
    created_at: str
    updated_at: str


class CallFailure(TypedDict, total=False):
    domain: str
    operation: str
    code: str
    message: str
    retryable: bool
    action: str


class Call(TypedDict, total=False):
    id: str
    assistant_id: Optional[str]
    phone_number_id: Optional[str]
    direction: CallDirection
    from_number: Optional[str]
    to_number: Optional[str]
    status: CallStatus
    failure: CallFailure
    started_at: Optional[str]
    answered_at: Optional[str]
    ended_at: Optional[str]
    duration_sec: Optional[int]
    transcript: Any
    structured_transcript: str
    transcript_display: List[Dict[str, Any]]
    summary: Optional[str]
    analysis: Dict[str, Any]
    sentiment: Optional[str]
    success: Optional[bool]
    recording_url: Optional[str]
    metadata: Dict[str, Any]
    created_at: str
    updated_at: str


class TranscriptTurn(TypedDict):
    role: str
    text: str


class Contact(TypedDict, total=False):
    id: str
    created: bool


class Campaign(TypedDict, total=False):
    id: str
    name: str
    status: CampaignStatus
    channel: str
    assistant_id: Optional[str]
    started_at: Optional[str]
    completed_at: Optional[str]
    created_at: str
    updated_at: str


class CampaignLead(TypedDict, total=False):
    id: str
    campaign_id: Optional[str]
    phone: Optional[str]
    name: Optional[str]
    email: Optional[str]
    status: str
    custom_fields: Dict[str, Any]


class CampaignStartResult(TypedDict, total=False):
    campaign_id: str
    status: str


class Me(TypedDict, total=False):
    api_key: Dict[str, Any]
    tenant: Dict[str, Any]
    user_id: Optional[str]
    plan: Optional[Dict[str, Any]]
    limits: Dict[str, Any]
    features: Dict[str, Any]

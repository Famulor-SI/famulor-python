"""Synchronous and asynchronous Famulor clients."""

from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator, Dict, Iterator, List, Mapping, Optional, Sequence, Union, cast

import httpx

from . import _base as b
from ._errors import APIConnectionError, APITimeoutError, error_from_response
from .types import Assistant, Call, Campaign, CampaignLead, CampaignStartResult, Contact, Me, TranscriptTurn

__all__ = ["Famulor", "AsyncFamulor"]

LeadInput = Mapping[str, Any]


def _options(
    api_key: Optional[str],
    base_url: Optional[str],
    timeout: Union[float, httpx.Timeout],
    max_retries: int,
    default_headers: Optional[Mapping[str, str]],
) -> b.ClientOptions:
    if max_retries < 0:
        raise ValueError("max_retries must be >= 0")
    return b.ClientOptions(
        api_key=b.resolve_api_key(api_key),
        base_url=b.normalize_base_url(base_url),
        timeout=timeout,
        max_retries=max_retries,
        default_headers=dict(default_headers or {}),
    )


def _call_body(assistant_id: str, to_number: str, phone_number_id: Optional[str],
               variables: Optional[Mapping[str, Any]], lead: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    if not assistant_id or not to_number:
        raise ValueError("assistant_id and to_number (E.164, e.g. +4930123456) are required.")
    return b.drop_none({
        "assistant_id": assistant_id,
        "to_number": to_number,
        "phone_number_id": phone_number_id,
        "variables": dict(variables) if variables else None,
        "lead": dict(lead) if lead else None,
    })


def _contact_body(phone: Optional[str], email: Optional[str], name: Optional[str],
                  tags: Optional[Sequence[str]], custom_fields: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    if not phone and not email:
        raise ValueError("A contact needs a phone (E.164) or an email.")
    return b.drop_none({
        "phone": phone, "email": email, "name": name,
        "tags": list(tags) if tags else None,
        "custom_fields": dict(custom_fields) if custom_fields else None,
    })


# ---------------------------------------------------------------- sync ----


class _SyncResource:
    def __init__(self, client: "Famulor") -> None:
        self._c = client


class Assistants(_SyncResource):
    def list(self, *, limit: Optional[int] = None, offset: Optional[int] = None) -> List[Assistant]:
        """``GET /assistants``"""
        return cast(List[Assistant], self._c.get("/assistants", params={"limit": limit, "offset": offset}))

    def get(self, assistant_id: str) -> Assistant:
        """``GET /assistants/{id}``"""
        return cast(Assistant, self._c.get(f"/assistants/{b.path_segment(assistant_id)}"))

    def iter(self, *, page_size: int = 100) -> Iterator[Assistant]:
        yield from cast(Iterator[Assistant], self._c.paginate("/assistants", page_size=page_size))


class Calls(_SyncResource):
    def create(self, *, assistant_id: str, to_number: str, phone_number_id: Optional[str] = None,
               variables: Optional[Mapping[str, Any]] = None, lead: Optional[Mapping[str, Any]] = None) -> Call:
        """``POST /calls`` – places a REAL outbound call and consumes credits. Never retried automatically."""
        return cast(Call, self._c.post("/calls", json=_call_body(assistant_id, to_number, phone_number_id, variables, lead)))

    def get(self, call_id: str) -> Call:
        """``GET /calls/{id}`` – includes transcript, summary and analysis once available."""
        return cast(Call, self._c.get(f"/calls/{b.path_segment(call_id)}"))

    def list(self, **filters: Any) -> List[Call]:
        """``GET /calls`` – filters: assistant_id, campaign_id, status, direction, sort, from, to,
        sentiment, success, q, limit, offset. Use ``from_`` for the ``from`` parameter."""
        return cast(List[Call], self._c.get("/calls", params=_call_filters(filters)))

    def iter(self, *, page_size: int = 100, **filters: Any) -> Iterator[Call]:
        yield from cast(Iterator[Call], self._c.paginate("/calls", params=_call_filters(filters), page_size=page_size))

    def transcript(self, call_id: str) -> List[TranscriptTurn]:
        """Fetch a call and return its transcript as ``[{"role", "text"}]``."""
        return cast(List[TranscriptTurn], b.extract_transcript(self.get(call_id)))


class Leads(_SyncResource):
    def create(self, *, phone: Optional[str] = None, email: Optional[str] = None, name: Optional[str] = None,
               tags: Optional[Sequence[str]] = None, custom_fields: Optional[Mapping[str, Any]] = None) -> Contact:
        """``POST /leads`` – create (or merge into) an Audience contact."""
        return cast(Contact, self._c.post("/leads", json=_contact_body(phone, email, name, tags, custom_fields)))

    def list(self, **params: Any) -> List[Dict[str, Any]]:
        """``GET /leads`` – Audience contacts."""
        return cast(List[Dict[str, Any]], self._c.get("/leads", params=params))


class Campaigns(_SyncResource):
    def list(self, *, status: Optional[str] = None, limit: Optional[int] = None, offset: Optional[int] = None) -> List[Campaign]:
        """``GET /campaigns``"""
        return cast(List[Campaign], self._c.get("/campaigns", params={"status": status, "limit": limit, "offset": offset}))

    def get(self, campaign_id: str) -> Campaign:
        return cast(Campaign, self._c.get(f"/campaigns/{b.path_segment(campaign_id)}"))

    def start(self, campaign_id: str) -> CampaignStartResult:
        """``POST /campaigns/{id}/start`` – starts REAL outreach. Never retried automatically."""
        return cast(CampaignStartResult, self._c.post(f"/campaigns/{b.path_segment(campaign_id)}/start"))

    def stop(self, campaign_id: str) -> Dict[str, Any]:
        return cast(Dict[str, Any], self._c.post(f"/campaigns/{b.path_segment(campaign_id)}/stop"))

    def add_leads(self, campaign_id: str, leads: Union[LeadInput, Sequence[LeadInput]]) -> Union[CampaignLead, List[CampaignLead]]:
        """``POST /campaigns/{id}/leads`` – one lead dict or a list (each needs ``phone``)."""
        body: Any = dict(leads) if isinstance(leads, Mapping) else [dict(x) for x in leads]
        return cast(Union[CampaignLead, List[CampaignLead]], self._c.post(f"/campaigns/{b.path_segment(campaign_id)}/leads", json=body))


class Famulor:
    """Synchronous Famulor API v1 client.

    >>> client = Famulor(api_key="fam_...")            # or set FAMULOR_API_KEY
    >>> client.assistants.list(limit=10)
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: Union[float, httpx.Timeout] = b.DEFAULT_TIMEOUT,
        max_retries: int = b.DEFAULT_MAX_RETRIES,
        default_headers: Optional[Mapping[str, str]] = None,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._opts = _options(api_key, base_url, timeout, max_retries, default_headers)
        self._own_client = http_client is None
        self._http = http_client or httpx.Client(timeout=timeout)
        self.assistants = Assistants(self)
        self.calls = Calls(self)
        self.leads = Leads(self)
        self.campaigns = Campaigns(self)

    @property
    def base_url(self) -> str:
        return self._opts.base_url

    # -- generic -----------------------------------------------------------
    def request(self, method: str, path: str, *, params: Optional[b.Params] = None, json: Any = None,
                raw: bool = False) -> Any:
        """Call any API v1 operation. Returns ``data`` from the envelope (or the full body with ``raw=True``)."""
        method = method.upper()
        url = self._opts.base_url + "/" + path.lstrip("/")
        attempt = 0
        while True:
            try:
                resp = self._http.request(method, url, params=b.clean_params(params), json=json, headers=self._opts.headers())
            except httpx.TimeoutException as e:
                if b.should_retry(method, attempt, self._opts.max_retries, None):
                    time.sleep(b.retry_delay(attempt, None)); attempt += 1; continue
                raise APITimeoutError(request=e.request) from e
            except httpx.TransportError as e:
                if b.should_retry(method, attempt, self._opts.max_retries, None):
                    time.sleep(b.retry_delay(attempt, None)); attempt += 1; continue
                raise APIConnectionError(str(e) or "Connection error.", request=getattr(e, "request", None)) from e
            if resp.is_success:
                if resp.status_code == 204 or not resp.content:
                    return None
                payload = resp.json()
                return payload if raw else b.unwrap(payload)
            if b.should_retry(method, attempt, self._opts.max_retries, resp.status_code):
                time.sleep(b.retry_delay(attempt, b.parse_retry_after(resp))); attempt += 1; continue
            raise error_from_response(resp)

    def get(self, path: str, *, params: Optional[b.Params] = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, *, json: Any = None, params: Optional[b.Params] = None) -> Any:
        return self.request("POST", path, json=json, params=params)

    def patch(self, path: str, *, json: Any = None) -> Any:
        return self.request("PATCH", path, json=json)

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)

    def paginate(self, path: str, *, params: Optional[b.Params] = None, page_size: int = 100) -> Iterator[Dict[str, Any]]:
        """Iterate every item of a ``limit``/``offset`` list endpoint."""
        page_size = max(1, min(page_size, 200))
        offset = 0
        while True:
            body = self.request("GET", path, params={**(params or {}), "limit": page_size, "offset": offset}, raw=True)
            items = body.get("data") or []
            yield from items
            total = ((body.get("meta") or {}).get("pagination") or {}).get("total")
            offset += len(items)
            if not items or len(items) < page_size or (isinstance(total, int) and offset >= total):
                return

    def me(self) -> Me:
        """``GET /me`` – inspect the current credential (no scope required)."""
        return cast(Me, self.get("/me"))

    def close(self) -> None:
        if self._own_client:
            self._http.close()

    def __enter__(self) -> "Famulor":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def _call_filters(filters: Mapping[str, Any]) -> Dict[str, Any]:
    out = dict(filters)
    if "from_" in out:
        out["from"] = out.pop("from_")
    return out


# --------------------------------------------------------------- async ----


class _AsyncResource:
    def __init__(self, client: "AsyncFamulor") -> None:
        self._c = client


class AsyncAssistants(_AsyncResource):
    async def list(self, *, limit: Optional[int] = None, offset: Optional[int] = None) -> List[Assistant]:
        return cast(List[Assistant], await self._c.get("/assistants", params={"limit": limit, "offset": offset}))

    async def get(self, assistant_id: str) -> Assistant:
        return cast(Assistant, await self._c.get(f"/assistants/{b.path_segment(assistant_id)}"))

    def iter(self, *, page_size: int = 100) -> AsyncIterator[Dict[str, Any]]:
        return self._c.paginate("/assistants", page_size=page_size)


class AsyncCalls(_AsyncResource):
    async def create(self, *, assistant_id: str, to_number: str, phone_number_id: Optional[str] = None,
                     variables: Optional[Mapping[str, Any]] = None, lead: Optional[Mapping[str, Any]] = None) -> Call:
        return cast(Call, await self._c.post("/calls", json=_call_body(assistant_id, to_number, phone_number_id, variables, lead)))

    async def get(self, call_id: str) -> Call:
        return cast(Call, await self._c.get(f"/calls/{b.path_segment(call_id)}"))

    async def list(self, **filters: Any) -> List[Call]:
        return cast(List[Call], await self._c.get("/calls", params=_call_filters(filters)))

    def iter(self, *, page_size: int = 100, **filters: Any) -> AsyncIterator[Dict[str, Any]]:
        return self._c.paginate("/calls", params=_call_filters(filters), page_size=page_size)

    async def transcript(self, call_id: str) -> List[TranscriptTurn]:
        return cast(List[TranscriptTurn], b.extract_transcript(await self.get(call_id)))


class AsyncLeads(_AsyncResource):
    async def create(self, *, phone: Optional[str] = None, email: Optional[str] = None, name: Optional[str] = None,
                     tags: Optional[Sequence[str]] = None, custom_fields: Optional[Mapping[str, Any]] = None) -> Contact:
        return cast(Contact, await self._c.post("/leads", json=_contact_body(phone, email, name, tags, custom_fields)))

    async def list(self, **params: Any) -> List[Dict[str, Any]]:
        return cast(List[Dict[str, Any]], await self._c.get("/leads", params=params))


class AsyncCampaigns(_AsyncResource):
    async def list(self, *, status: Optional[str] = None, limit: Optional[int] = None, offset: Optional[int] = None) -> List[Campaign]:
        return cast(List[Campaign], await self._c.get("/campaigns", params={"status": status, "limit": limit, "offset": offset}))

    async def get(self, campaign_id: str) -> Campaign:
        return cast(Campaign, await self._c.get(f"/campaigns/{b.path_segment(campaign_id)}"))

    async def start(self, campaign_id: str) -> CampaignStartResult:
        return cast(CampaignStartResult, await self._c.post(f"/campaigns/{b.path_segment(campaign_id)}/start"))

    async def stop(self, campaign_id: str) -> Dict[str, Any]:
        return cast(Dict[str, Any], await self._c.post(f"/campaigns/{b.path_segment(campaign_id)}/stop"))

    async def add_leads(self, campaign_id: str, leads: Union[LeadInput, Sequence[LeadInput]]) -> Union[CampaignLead, List[CampaignLead]]:
        body: Any = dict(leads) if isinstance(leads, Mapping) else [dict(x) for x in leads]
        return cast(Union[CampaignLead, List[CampaignLead]], await self._c.post(f"/campaigns/{b.path_segment(campaign_id)}/leads", json=body))


class AsyncFamulor:
    """Asynchronous Famulor API v1 client (``async with AsyncFamulor() as client: ...``)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: Union[float, httpx.Timeout] = b.DEFAULT_TIMEOUT,
        max_retries: int = b.DEFAULT_MAX_RETRIES,
        default_headers: Optional[Mapping[str, str]] = None,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._opts = _options(api_key, base_url, timeout, max_retries, default_headers)
        self._own_client = http_client is None
        self._http = http_client or httpx.AsyncClient(timeout=timeout)
        self.assistants = AsyncAssistants(self)
        self.calls = AsyncCalls(self)
        self.leads = AsyncLeads(self)
        self.campaigns = AsyncCampaigns(self)

    @property
    def base_url(self) -> str:
        return self._opts.base_url

    async def request(self, method: str, path: str, *, params: Optional[b.Params] = None, json: Any = None,
                      raw: bool = False) -> Any:
        method = method.upper()
        url = self._opts.base_url + "/" + path.lstrip("/")
        attempt = 0
        while True:
            try:
                resp = await self._http.request(method, url, params=b.clean_params(params), json=json, headers=self._opts.headers())
            except httpx.TimeoutException as e:
                if b.should_retry(method, attempt, self._opts.max_retries, None):
                    await asyncio.sleep(b.retry_delay(attempt, None)); attempt += 1; continue
                raise APITimeoutError(request=e.request) from e
            except httpx.TransportError as e:
                if b.should_retry(method, attempt, self._opts.max_retries, None):
                    await asyncio.sleep(b.retry_delay(attempt, None)); attempt += 1; continue
                raise APIConnectionError(str(e) or "Connection error.", request=getattr(e, "request", None)) from e
            if resp.is_success:
                if resp.status_code == 204 or not resp.content:
                    return None
                payload = resp.json()
                return payload if raw else b.unwrap(payload)
            if b.should_retry(method, attempt, self._opts.max_retries, resp.status_code):
                await asyncio.sleep(b.retry_delay(attempt, b.parse_retry_after(resp))); attempt += 1; continue
            raise error_from_response(resp)

    async def get(self, path: str, *, params: Optional[b.Params] = None) -> Any:
        return await self.request("GET", path, params=params)

    async def post(self, path: str, *, json: Any = None, params: Optional[b.Params] = None) -> Any:
        return await self.request("POST", path, json=json, params=params)

    async def patch(self, path: str, *, json: Any = None) -> Any:
        return await self.request("PATCH", path, json=json)

    async def delete(self, path: str) -> Any:
        return await self.request("DELETE", path)

    async def paginate(self, path: str, *, params: Optional[b.Params] = None, page_size: int = 100) -> AsyncIterator[Dict[str, Any]]:
        page_size = max(1, min(page_size, 200))
        offset = 0
        while True:
            body = await self.request("GET", path, params={**(params or {}), "limit": page_size, "offset": offset}, raw=True)
            items = body.get("data") or []
            for item in items:
                yield item
            total = ((body.get("meta") or {}).get("pagination") or {}).get("total")
            offset += len(items)
            if not items or len(items) < page_size or (isinstance(total, int) and offset >= total):
                return

    async def me(self) -> Me:
        return cast(Me, await self.get("/me"))

    async def aclose(self) -> None:
        if self._own_client:
            await self._http.aclose()

    async def __aenter__(self) -> "AsyncFamulor":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

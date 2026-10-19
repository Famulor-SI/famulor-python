import hashlib
import hmac
import json

import httpx
import pytest
import respx

import famulor
from famulor import AsyncFamulor, Famulor
from famulor._base import extract_transcript, normalize_base_url

BASE = "https://app.famulor.io/api/v1"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("famulor._client.time.sleep", lambda s: None)

    async def _fast(_s):
        return None

    monkeypatch.setattr("famulor._client.asyncio.sleep", _fast)
    monkeypatch.delenv("FAMULOR_API_KEY", raising=False)
    monkeypatch.delenv("FAMULOR_BASE_URL", raising=False)


@pytest.fixture
def client():
    with Famulor(api_key="fam_test") as c:
        yield c


def test_requires_key():
    with pytest.raises(ValueError):
        Famulor()


def test_env_key(monkeypatch):
    monkeypatch.setenv("FAMULOR_API_KEY", "fam_env")
    assert Famulor()._opts.api_key == "fam_env"


@pytest.mark.parametrize(
    "given,expected",
    [
        (None, BASE),
        ("https://app.example.com", "https://app.example.com/api/v1"),
        ("app.example.com/", "https://app.example.com/api/v1"),
        ("https://app.example.com/api/v1/", "https://app.example.com/api/v1"),
        ("http://localhost:8080", "http://localhost:8080/api/v1"),
    ],
)
def test_base_url(given, expected):
    assert normalize_base_url(given) == expected


def test_rejects_plain_http():
    with pytest.raises(ValueError):
        normalize_base_url("http://evil.example.com")


@respx.mock
def test_list_assistants_auth_header_and_params(client):
    route = respx.get(f"{BASE}/assistants").mock(
        return_value=httpx.Response(200, json={"data": [{"id": "a1", "name": "Support"}], "meta": {"pagination": {"total": 1}}})
    )
    out = client.assistants.list(limit=10)
    assert out == [{"id": "a1", "name": "Support"}]
    req = route.calls.last.request
    assert req.headers["authorization"] == "Bearer fam_test"
    assert req.headers["user-agent"].startswith("famulor-python/")
    assert req.url.params["limit"] == "10"
    assert "offset" not in req.url.params


@respx.mock
def test_get_assistant_escapes_id(client):
    route = respx.get(f"{BASE}/assistants/a%2F1").mock(return_value=httpx.Response(200, json={"data": {"id": "a/1"}}))
    assert client.assistants.get("a/1")["id"] == "a/1"
    assert route.called


@respx.mock
def test_create_call_body(client):
    route = respx.post(f"{BASE}/calls").mock(return_value=httpx.Response(201, json={"data": {"id": "c1", "status": "queued"}}))
    out = client.calls.create(assistant_id="a1", to_number="+4930123456", variables={"x": "y"})
    assert out == {"id": "c1", "status": "queued"}
    assert json.loads(route.calls.last.request.content) == {"assistant_id": "a1", "to_number": "+4930123456", "variables": {"x": "y"}}


def test_create_call_validation(client):
    with pytest.raises(ValueError):
        client.calls.create(assistant_id="", to_number="+49")


@respx.mock
def test_write_never_retried(client):
    route = respx.post(f"{BASE}/calls").mock(return_value=httpx.Response(503, json={"error": {"code": "unavailable", "message": "x"}}))
    with pytest.raises(famulor.InternalServerError):
        client.calls.create(assistant_id="a1", to_number="+4930123456")
    assert route.call_count == 1


@respx.mock
def test_get_retries_on_429_then_succeeds(client):
    route = respx.get(f"{BASE}/calls/c1").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "1"}, json={"error": {"code": "rate_limited", "message": "slow"}}),
            httpx.Response(200, json={"data": {"id": "c1"}}),
        ]
    )
    assert client.calls.get("c1")["id"] == "c1"
    assert route.call_count == 2


@respx.mock
def test_rate_limit_error_after_retries():
    c = Famulor(api_key="fam_test", max_retries=1)
    route = respx.get(f"{BASE}/calls").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "7"}, json={"error": {"code": "rate_limited", "message": "slow"}})
    )
    with pytest.raises(famulor.RateLimitError) as ei:
        c.calls.list()
    assert ei.value.retry_after == 7.0 and ei.value.code == "rate_limited" and ei.value.status_code == 429
    assert route.call_count == 2


@pytest.mark.parametrize(
    "status,exc",
    [
        (400, famulor.BadRequestError),
        (401, famulor.AuthenticationError),
        (403, famulor.PermissionDeniedError),
        (404, famulor.NotFoundError),
        (409, famulor.ConflictError),
        (500, famulor.InternalServerError),
    ],
)
@respx.mock
def test_error_mapping(client, status, exc):
    respx.get(f"{BASE}/me").mock(return_value=httpx.Response(status, json={"error": {"code": "c_x", "message": "Nope"}}))
    with pytest.raises(exc) as ei:
        client.me()
    assert ei.value.code == "c_x" and ei.value.message == "Nope"
    assert isinstance(ei.value, famulor.APIStatusError)


@respx.mock
def test_non_json_error(client):
    respx.get(f"{BASE}/me").mock(return_value=httpx.Response(502, text="Bad gateway"))
    c = Famulor(api_key="fam_test", max_retries=0)
    with pytest.raises(famulor.InternalServerError) as ei:
        c.me()
    assert "Bad gateway" in ei.value.message


@respx.mock
def test_connection_error_retried_for_get_only():
    c = Famulor(api_key="fam_test", max_retries=2)
    route = respx.get(f"{BASE}/me").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(famulor.APIConnectionError):
        c.me()
    assert route.call_count == 3
    post = respx.post(f"{BASE}/campaigns/k1/start").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(famulor.APITimeoutError):
        c.campaigns.start("k1")
    assert post.call_count == 1


@respx.mock
def test_pagination(client):
    pages = [
        httpx.Response(200, json={"data": [{"id": "1"}, {"id": "2"}], "meta": {"pagination": {"total": 3}}}),
        httpx.Response(200, json={"data": [{"id": "3"}], "meta": {"pagination": {"total": 3}}}),
    ]
    route = respx.get(f"{BASE}/calls").mock(side_effect=pages)
    ids = [c["id"] for c in client.calls.iter(page_size=2, status="completed", from_="2026-10-01")]
    assert ids == ["1", "2", "3"]
    second = route.calls[1].request.url.params
    assert second["offset"] == "2" and second["status"] == "completed" and second["from"] == "2026-10-01"


@respx.mock
def test_leads_and_campaigns(client):
    lead = respx.post(f"{BASE}/leads").mock(return_value=httpx.Response(200, json={"data": {"id": "l1", "created": True}}))
    assert client.leads.create(phone="+491701234567", tags=["vip"])["id"] == "l1"
    assert json.loads(lead.calls.last.request.content) == {"phone": "+491701234567", "tags": ["vip"]}
    with pytest.raises(ValueError):
        client.leads.create(name="no channel")
    respx.get(f"{BASE}/campaigns").mock(return_value=httpx.Response(200, json={"data": [{"id": "k1", "status": "draft"}]}))
    assert client.campaigns.list(status="draft")[0]["id"] == "k1"
    start = respx.post(f"{BASE}/campaigns/k1/start").mock(return_value=httpx.Response(200, json={"data": {"campaign_id": "k1", "status": "running"}}))
    assert client.campaigns.start("k1")["status"] == "running"
    assert start.calls.last.request.content in (b"", b"null")
    add = respx.post(f"{BASE}/campaigns/k1/leads").mock(return_value=httpx.Response(201, json={"data": [{"id": "x"}]}))
    client.campaigns.add_leads("k1", [{"phone": "+491"}])
    assert json.loads(add.calls.last.request.content) == [{"phone": "+491"}]


@respx.mock
def test_generic_request_raw_and_204(client):
    respx.get(f"{BASE}/phone-numbers").mock(return_value=httpx.Response(200, json={"data": [], "meta": {"pagination": {"total": 0}}}))
    assert client.request("get", "phone-numbers", raw=True)["meta"]["pagination"]["total"] == 0
    respx.delete(f"{BASE}/leads/l1").mock(return_value=httpx.Response(204))
    assert client.delete("/leads/l1") is None


@respx.mock
def test_white_label_base_url():
    c = Famulor(api_key="fam_test", base_url="app.example.com")
    route = respx.get("https://app.example.com/api/v1/assistants").mock(return_value=httpx.Response(200, json={"data": []}))
    assert c.assistants.list() == []
    assert route.called


def test_transcript_extraction_variants():
    assert extract_transcript({"transcript_display": [{"kind": "message", "role": "assistant", "text": "Hi"}, {"kind": "tool", "name": "x"}]}) == [
        {"role": "assistant", "text": "Hi"}
    ]
    assert extract_transcript({"transcript": [{"role": "user", "content": "Hello"}]}) == [{"role": "user", "text": "Hello"}]
    assert extract_transcript({"transcript": {"items": [{"role": "user", "content": ["a", "b"]}]}}) == [{"role": "user", "text": "a b"}]
    assert extract_transcript({"structured_transcript": "Assistant: Hi\nUser: Yo"}) == [
        {"role": "assistant", "text": "Hi"},
        {"role": "user", "text": "Yo"},
    ]
    assert extract_transcript({"transcript": None}) == []


@respx.mock
def test_calls_transcript(client):
    respx.get(f"{BASE}/calls/c1").mock(return_value=httpx.Response(200, json={"data": {"id": "c1", "transcript": [{"role": "assistant", "content": "Hallo"}]}}))
    assert client.calls.transcript("c1") == [{"role": "assistant", "text": "Hallo"}]


def test_verify_signature():
    body = b'{"event":"booking.created"}'
    sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert famulor.verify_signature(body, sig, "s3cret")
    assert not famulor.verify_signature(body, sig, "wrong")
    assert not famulor.verify_signature(body + b" ", sig, "s3cret")
    assert not famulor.verify_signature(body, None, "s3cret")


# ----------------------------------------------------------- async ----


@respx.mock
async def test_async_client():
    respx.get(f"{BASE}/assistants").mock(return_value=httpx.Response(200, json={"data": [{"id": "a1"}]}))
    route = respx.get(f"{BASE}/calls").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(200, json={"data": [{"id": "1"}], "meta": {"pagination": {"total": 1}}}),
        ]
    )
    post = respx.post(f"{BASE}/calls").mock(return_value=httpx.Response(429, json={"error": {"code": "rate_limited", "message": "x"}}))
    async with AsyncFamulor(api_key="fam_test") as c:
        assert (await c.assistants.list())[0]["id"] == "a1"
        assert [x["id"] async for x in c.calls.iter()] == ["1"]
        assert route.call_count == 2
        with pytest.raises(famulor.RateLimitError):
            await c.calls.create(assistant_id="a1", to_number="+4930")
        assert post.call_count == 1


@respx.mock
async def test_async_transcript_and_errors():
    respx.get(f"{BASE}/calls/c9").mock(return_value=httpx.Response(404, json={"error": {"code": "not_found", "message": "gone"}}))
    async with AsyncFamulor(api_key="fam_test") as c:
        with pytest.raises(famulor.NotFoundError):
            await c.calls.transcript("c9")


def test_status_literals_match_api_enums():
    # Allowed values as reported by the live API's 400 validation messages (checked 2026-10-19).
    from typing import get_args

    from famulor.types import CallStatus, CampaignStatus

    assert list(get_args(CallStatus)) == ["queued", "ringing", "in_progress", "completed", "failed", "no_answer", "busy"]
    assert list(get_args(CampaignStatus)) == ["draft", "scheduled", "running", "paused", "completed", "archived"]

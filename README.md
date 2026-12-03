# famulor – Python client for the Famulor API v1

Typed, `httpx`-based Python client for [Famulor](https://www.famulor.io), the AI voice agent platform.
It covers assistants, outbound calls, call transcripts, Audience contacts (leads) and campaigns, and
gives you a generic `request()` for every other operation in the
[API reference](https://docs.famulor.io/api-reference/introduction).

```bash
pip install famulor
```

Requires Python 3.9+ and a workspace with **API Access**.

## First request: list assistants

Set `FAMULOR_API_KEY` in your environment without committing it to source control, then try:

```python
import os

from famulor import Famulor

client = Famulor(api_key=os.environ["FAMULOR_API_KEY"])
for assistant in client.assistants.list(limit=5):
    print(assistant["id"], assistant["name"])
```

This request is read-only. For a template you can review or import, see [Famulor Examples](https://github.com/Famulor-SI/examples).

## Authentication

Create a workspace API key under **Settings → API & MCP** (`fam_...`), or use an OAuth 2.0 access
token (`fam_at_...`, Authorization Code + PKCE). Keep credentials on the server.

```python
from famulor import Famulor

client = Famulor(api_key="fam_...")      # or set FAMULOR_API_KEY
for a in client.assistants.list(limit=10):
    print(a["id"], a["name"])
```

### White-label domains

```python
client = Famulor(api_key="fam_...", base_url="https://app.example.com")   # /api/v1 is added for you
```

`FAMULOR_BASE_URL` works too. The default is `https://app.famulor.io/api/v1`.

## Usage

```python
# Calls (create places a REAL call and consumes credits)
call = client.calls.create(assistant_id="…", to_number="+4930123456", variables={"customer_name": "Ada"})
call = client.calls.get(call["id"])
turns = client.calls.transcript(call["id"])       # [{"role": "assistant", "text": "…"}, …]
recent = client.calls.list(status="completed", limit=20)
for c in client.calls.iter(assistant_id="…"):     # auto-pagination
    ...

# Audience contacts (leads)
contact = client.leads.create(phone="+491701234567", name="Ada Lovelace", tags=["vip"])

# Campaigns
campaigns = client.campaigns.list(status="draft")
client.campaigns.add_leads(campaign_id, [{"phone": "+491701234567", "name": "Ada"}])
client.campaigns.start(campaign_id)                # starts REAL outreach

# Anything else in the API reference
client.request("GET", "/phone-numbers", params={"limit": 50})
client.me()                                        # inspect the current credential
```

### Async

```python
from famulor import AsyncFamulor

async with AsyncFamulor() as client:
    assistants = await client.assistants.list()
    async for call in client.calls.iter(status="completed"):
        ...
```

## Errors, rate limits and retries

Every failure raises a subclass of `famulor.FamulorError`:

| Exception | When |
|---|---|
| `BadRequestError` | 400 `invalid_request` |
| `AuthenticationError` | 401 – missing/invalid/revoked credential |
| `PermissionDeniedError` | 403 – scope, role or plan (incl. `api_access_required`) |
| `NotFoundError` | 404 |
| `ConflictError` | 409 |
| `RateLimitError` | 429 – `retry_after` holds the server's `Retry-After` in seconds |
| `InternalServerError` | 5xx |
| `APIConnectionError` / `APITimeoutError` | no HTTP response |

`APIStatusError` exposes `status_code`, `code` (stable Famulor error code), `message` and `body`.

Read requests (`GET`) are retried up to `max_retries` (default 2) on 429/502/503/504 and network
errors, honouring `Retry-After`. **Write requests are never retried automatically**, so a call or
campaign is never started twice. The API allows 120 requests/min per credential and 600 per workspace.

## Webhook signatures

Booking and variable webhooks are signed with `X-Famulor-Signature: sha256=<hex>`:

```python
from famulor import verify_signature

if not verify_signature(request.body, request.headers.get("X-Famulor-Signature"), secret):
    return 401
```

Verify against the raw bytes before parsing JSON. Post-call webhooks are unsigned.

## Related

- REST API: https://docs.famulor.io/api-reference/introduction
- TypeScript SDK: `npm install famulor-sdk` · CLI: `npm install -g famulor`
- MCP server for AI clients: `https://app.famulor.io/mcp`

## License

MIT © BEK Service GmbH. Contact: sales@famulor.io

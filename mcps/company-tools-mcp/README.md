# Company tools MCP server

_Versión en español: [README.es.md](./README.es.md)._

An MCP server that exposes Nexova's company tools (incidents and inventory) so that any authorised MCP client can use them. It relies on the services that
already exist (`services/api`); it does not replace them.

**State of the work:** server, OAuth, tools, permissions, error codes and log; the [support agent](../../services/api/support_agent/README.md) reads tickets only through this server. Run in [MCP Playground](./PLAYGROUND.md) with a real OAuth provider (Auth0) on 2026-12-04.

## Tools

Names, fields and values are those of the company API (`services/api`; ticket rules in `packages/shared/incidents/contract.json`). A client discovers all of
this with `tools/list`: every tool carries its description, input schema and output schema.

| Tool | What it does | Permission | Company API |
| --- | --- | --- | --- |
| `get_incident` | Current data and status of one ticket | `incidents:read` | `GET /api/incidents/{id}` |
| `list_incidents` | Search tickets by status and category, newest first | `incidents:read` | `GET /api/incidents` |
| `create_incident` | Open a ticket (always `open`) | `incidents:write` | `POST /api/incidents` |
| `update_incident` | Change the content of an `open` or `in_progress` ticket, never its status | `incidents:write` | `PATCH /api/incidents/{id}` |
| `change_incident_status` | Move a ticket through its life cycle | `incidents:write` | `PATCH /api/incidents/{id}/status` |
| `inventory_products` | **Look up** products and stock; refuses any change | `inventory:read` | `GET /inventory/products`, `/{id}` |

### Inputs

| Tool | Inputs (`*` = required) |
| --- | --- |
| `get_incident` | `incident_id`* (`NXV-000054`) |
| `list_incidents` | `status` and `category` (lists: any of them), `client_company` (names that contain it), `limit` (1–20, default 10) |
| `create_incident` | `title`*, `description`*, `category`*, `origin`*, `branch`* (`central` if none), `client_company`, `agent_id`, `customer_email` |
| `update_incident` | `incident_id`*, and at least one of the fields of `create_incident` |
| `change_incident_status` | `incident_id`*, `status`*, `satisfaction_score` (1–5, only with `resolved`), `discard_reason` (required with `discarded`) |
| `inventory_products` | `operation` (only `read`), `office`, `category`, `product_id` |

- `category` (tickets): `TECHNICAL`, `BILLING`, `ACCESS`, `HR_QUERY`, `COMPLAINT`. `origin`: `customer`, `branch`, `internal`.
- `status`: `open`, `in_progress`, `resolved`, `discarded`. Allowed: `open` → `in_progress`, `discarded`; `in_progress` → `resolved`, `open`, `discarded`; `resolved` or `discarded` → `open`.
- Lengths: `title` 3–120, `description` 5–1000, `branch` 1–60, `client_company` 1–120, `discard_reason` 5–300 characters; `agent_id` like `AGT-08`. The input schemas say
  them too (those of `packages/shared/incidents/contract.json`).
- `office`: `Valencia`, `Miami`. `category` (inventory): `hardware`, `peripherals`, `office_supplies`, `training_materials`.
- An optional input sent empty (`""` or `[]`) counts as not given: forms such as the one of MCP Playground send the blank fields that way.

### Outputs

- **Ticket** (`get_incident`, `create_incident`, `update_incident`, `change_incident_status`): `id`, `title`, `description`, `category`, `status`, `origin`, `branch`,
  `client_company`, `agent_id`, `satisfaction_score`, `discard_reason`, `allowed_transitions`, `editable`, `created_at`, `updated_at`.
- **`list_incidents`**: `total` and `items` (`id`, `title`, `category`, `status`, `origin`, `branch`, `created_at`, `updated_at`).
- **`inventory_products`**: `total` and `items` (`id`, `name`, `sku`, `category`, `office`, `current_stock`, `minimum_stock`).

The customer's email and the history of a ticket are never returned.

### The inventory is read only

Refused out loud with the error `read_only`, not just missing: another `operation`, an argument that is not one of its filters (`current_stock`, `name`...),
or a call to a tool that would write (`update_stock`, `create_product`...). Besides, the server's inventory client only knows how to `GET`.

## Least privilege

| Permission (scope) | Tools it opens |
| --- | --- |
| `incidents:read` | `get_incident`, `list_incidents` |
| `incidents:write` | `create_incident`, `update_incident`, `change_incident_status` (it does not include reading) |
| `inventory:read` | `inventory_products`. No permission to write the inventory exists |

- Enforced with the `required_scopes` of MCP Auth. MCP Auth applies them per HTTP request, so the server reads which tool is called and uses the check that
  requires its permission (`company_tools_mcp/access.py`). Every tool checks again on its own.
- `tools/list` only shows what the token may use.
- Each tool reaches only the endpoint it needs; the inventory client has no way to write. Tickets come without the customer's email and history.
- The client's token is never passed on to the company API.
- Limit: the company API does not restrict these routes by role, so the account of this server could do more there than the tools allow. The restriction is this server.

## Results and errors

A call that works returns `isError: false` with the data in `structuredContent`, as the tool's output schema says. A failure is never a generic "error":

### Authentication: who are you? HTTP `401`

| Code | When |
| --- | --- |
| `missing_auth_header` | No `Authorization` header |
| `invalid_auth_header_format` | It is not `Bearer <token>` |
| `invalid_token` | Not a valid token: malformed, expired (60 s of clock margin), signed with another key, or the provider's keys cannot be read |
| `invalid_issuer` | Issued by another provider |
| `invalid_audience` | Issued for another service |

### Authorization: may you? HTTP `403`

| Code | When |
| --- | --- |
| `missing_required_scopes` | Valid token without the permission of the tool; `data.required_scope` names it |

Both carry a `WWW-Authenticate` header (with `error=`, and `scope=` on a `403`) and a JSON-RPC error, so an MCP client shows the real reason:

```json
{"jsonrpc": "2.0", "id": 7, "error": {"code": -32003, "message": "missing_required_scopes: this tool needs the permission 'incidents:write', which the token does not carry",
  "data": {"error": "missing_required_scopes", "required_scope": "incidents:write"}}}
```

`-32001` is authentication, `-32003` authorization.

### Validation and the rest: tool result with `isError: true`

The text of the result is `{"error": code, "message": ...}`:

| Code | Meaning |
| --- | --- |
| `invalid_input` | Validation: the data is not accepted (the message says which field) |
| `read_only` | An attempt to change the inventory |
| `not_found` | No such record |
| `conflict` | The state of the ticket does not allow it |
| `unknown_tool` | There is no tool with that name |
| `upstream_auth` | The company API refuses this server's account |
| `upstream_unavailable` | The company API does not answer |
| `internal_error` | Something unexpected failed here; no details are given |

A request over 1 MB is refused with HTTP `413`, `request_too_large`.

## Log of the calls

One line per tool call, and per request refused with `401` or `403` (logger `nexova.mcp.calls`, to the standard error of the server):

```
2026-12-04 18:40:12,101 INFO nexova.mcp.calls tool=change_incident_status client=nexova-agent subject=agent result=conflict target=NXV-000101 ms=9
2026-12-04 18:40:13,502 INFO nexova.mcp.calls tool=create_incident client=playground subject=agent result=missing_required_scopes target=- ms=-
```

`client` and `subject` come from the token (`-` when it was not accepted), `result` is `ok` or one of the codes above, `target` the ticket or product. Arguments,
tokens, emails and ticket texts are never written, and the library's own messages, which repeat what was sent, are silenced.

## Transport

**Streamable HTTP** (`/mcp`): the server is meant for several remote clients (the agent, other teams, MCP Playground), which stdio cannot serve, and HTTP is
where OAuth bearer tokens apply. Each request carries its token (stateless).

## OAuth ([MCP Auth](https://mcp-auth.dev/), `mcpauth`)

The server is a **resource server**: it never issues tokens, an external OAuth 2.1 / OIDC provider does. The auth helpers of FastMCP are not used.

- **Protected Resource Metadata** at `/.well-known/oauth-protected-resource/mcp` (public): which provider to ask.
- **Every** request to `/mcp` needs a bearer JWT signed by that provider, not expired, whose audience is this server. Without it: `401`, with a
  `WWW-Authenticate` header pointing to the metadata. No tool can be listed or called.
- Permissions (scopes): `incidents:read`, `incidents:write`, `inventory:read` (see Least privilege).

`mcpauth` is pinned to `0.2.0b1` (beta): the stable `0.1.1` has no Protected Resource Metadata.

## Settings (environment)

| Variable | What it is |
| --- | --- |
| `MCP_AUTH_ISSUER` | Address of the OAuth / OIDC provider (its issuer). Required |
| `MCP_AUTH_ISSUER_TYPE` | `oidc` (default) or `oauth` |
| `MCP_RESOURCE_URL` | Public address of this server's endpoint, ending in `/mcp`; also the audience the tokens must carry. Required |
| `MCP_HOST`, `MCP_PORT` | Where it listens (default `127.0.0.1:8900`) |
| `NEXOVA_API_URL` | The company API (default `http://127.0.0.1:8000`) |
| `NEXOVA_API_EMAIL`, `NEXOVA_API_PASSWORD` | The account of **this server** in that API (give it its own, not an administrator). Required |

Without the required ones the server does not start. The token a client presents to this server is **never** passed on to the company API: the server signs in with
its own account. The password is never logged or returned.

## Run and test

It has its own `uv` project (FastMCP needs Python 3.11; the API supports 3.10).

```bash
cd mcps/company-tools-mcp
uv run python -m company_tools_mcp     # with the variables above set
uv run python -m pytest tests          # OAuth and tools, end to end: made-up provider and the real API with throw-away data
```

The tests start `services/api` themselves (`uv run --project services/api`, or the Python named in `NEXOVA_API_PYTHON`), with a temporary data folder and no
database: your data and `.env` values are not used.

## Trying it from outside

Steps for MCP Playground, one flow per tool and the inventory write attempt: [PLAYGROUND.md](./PLAYGROUND.md). A token for a client:
`uv run python -m company_tools_mcp.get_token` (OAuth client credentials; `MCP_CLIENT_ID`, and `MCP_CLIENT_SECRET` or typed without being shown).

## Known limit

Older than this server: the company API can answer 500 to many authenticated requests at the same time. Here that shows as `upstream_unavailable`.

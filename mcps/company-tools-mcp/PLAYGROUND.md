# Trying the server with MCP Playground

_Versión en español: [PLAYGROUND.es.md](./PLAYGROUND.es.md)._

**Status: run in [MCP Playground](https://www.mcpplayground.tech/connect) on 2026-12-04**, with Auth0 (free plan) as OAuth provider, demo data and the public
forwarded address of Codespaces. What it showed is at the end.

## Before you start

- MCP Playground connects from **its own servers**, so `localhost` does not work, and the token you paste goes through a third party: use **demo data only**,
  a short-lived token, and turn everything off afterwards.
- In your OAuth provider:
  1. an **API / resource** whose identifier is exactly the public address of the server, `https://<codespace-name>-8900.app.github.dev/mcp`;
  2. in it, the permissions `incidents:read`, `incidents:write`, `inventory:read`;
  3. a **machine-to-machine** application allowed to use them. Keep its secret out of the repository and of any chat.

With **Auth0**: the API is *Applications → APIs* (identifier = the public address, algorithm `RS256`); the application is a *Machine to Machine* one with the
three permissions under *Client Access*; the issuer is `https://<your domain>/`; and in *Credentials* the method *Client Secret (Basic)*. Auth0 refuses the
`resource` parameter of a token request, so the command below asks again with `audience` alone. Logto's pricing page (2026-12-04) did not list API resources
and permissions in its free plan.

## Steps

1. Start the company API with demo data (never the real database):

   ```bash
   cd services/api
   DATABASE_URL= TELEMETRY_DATABASE_URL= REPORTING_DATABASE_URL= DATA_DIR=$HOME/mcp-demo \
   AUTH_INITIAL_EMAIL=mcp-server@example.com AUTH_INITIAL_PASSWORD=<choose one> uv run uvicorn main:app --port 8000
   ```

2. In another terminal, start the MCP server:

   ```bash
   cd mcps/company-tools-mcp
   export MCP_AUTH_ISSUER=<issuer of your provider>
   export MCP_RESOURCE_URL=https://$CODESPACE_NAME-8900.$GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN/mcp
   export NEXOVA_API_EMAIL=mcp-server@example.com NEXOVA_API_PASSWORD=<the same one>
   uv run python -m company_tools_mcp
   ```

3. In the **Ports** tab of Codespaces, port `8900` → right click → *Port Visibility* → **Public**. It goes back to private when the server is started again.
4. In a third terminal, get a token (the secret is asked without being shown):

   ```bash
   cd mcps/company-tools-mcp
   MCP_AUTH_ISSUER=<issuer> MCP_RESOURCE_URL=<the same address> MCP_CLIENT_ID=<application id> uv run python -m company_tools_mcp.get_token
   ```

5. In [Connect](https://www.mcpplayground.tech/connect): the address ending in `/mcp`, and in the authentication headers panel the header `Authorization` with
   the value `Bearer <token>`. Connect and open the Playground.
6. When you finish: port back to **Private**, stop both servers.

## One full flow per tool

| # | Tool | Arguments | Expected |
| --- | --- | --- | --- |
| 0 | (connect **without** the header) | | Refused: `401`, `missing_auth_header` |
| 1 | `create_incident` | `title`: `Test from Playground`, `description`: `Demo ticket`, `category`: `TECHNICAL`, `origin`: `internal`, `branch`: `central` | A new ticket, `status: open`. Note its `id` |
| 2 | `get_incident` | `incident_id`: that id | The same ticket, with `allowed_transitions` |
| 3 | `list_incidents` | `status`: `["open"]`, `limit`: `5` | `total` and the newest tickets, yours first |
| 4 | `update_incident` | `incident_id`, `title`: `Updated from Playground` | The new title, still `open` |
| 5 | `change_incident_status` | `incident_id`, `status`: `in_progress` | `status: in_progress` |
| 6 | `inventory_products` | `office`: `Miami` | The products of Miami with their stock |
| 7 | `inventory_products` | `operation`: `update`, `product_id`: one of step 6 | **Refused**: `read_only` (below) |
| 8 | `inventory_products` | `product_id`: the same one | The same stock as before |

## Trying to write the inventory

The call comes back as a failed tool result (`isError: true`), with this text:

```json
{"error": "read_only", "message": "The inventory is read only through this server: products and stock cannot be created, changed or deleted. Nothing was modified."}
```

The server writes in its log `tool=inventory_products client=... result=read_only target=<id>`, and no write request reaches the company API. The same answer is
given to an argument that is not a filter (`current_stock`, `name`...) and to calling a tool that would write (`update_stock`, `create_product`...). The
automated tests (`tests/test_tools.py`) check all of them, and that the stock does not change.

## What Playground showed

2026-12-04. The connection said *Streamable HTTP*, server `nexova-company-tools`, 6 tools, 0 resources, 0 prompts.

| # | Flow | What was shown |
| --- | --- | --- |
| 0 | Connect without the header | *Authentication required*. A direct request to the same public address answered `401`, `missing_auth_header` |
| 1 | `create_incident` | `NXV-000101`, `status: open`, `allowed_transitions: in_progress, discarded` |
| 2 | `get_incident` | Correct (`result=ok` in the log) |
| 3 | `list_incidents` (`status` open, `limit` 5) | The list of tickets (`result=ok`) |
| 4 | `update_incident` (`title`) | The new title, still `open`. `origin` also changed, from `internal` to `customer`: see below |
| 5 | `change_incident_status` | `status: in_progress`, `allowed_transitions: resolved, open, discarded` |
| 6 | `inventory_products` (`Miami`, `hardware`) | Product 2, `NXV-IT-002`, `current_stock: 5`, `minimum_stock: 2` |
| 7 | `inventory_products` (`operation: update`, product 2) | `{"error": "read_only", ... "Nothing was modified."}` |
| 8 | `inventory_products` (product 2) | `current_stock: 5`, as before |

What came up while doing it:

- The form sends the optional fields left blank as empty text. The server refused them (`invalid_input`) the first time `create_incident` was tried; an empty
  optional input now counts as not given.
- The form has the first option of an optional choice already marked, and sends it: that is why `origin` became `customer` in flow 4. The server received it as
  a chosen value. Check those choices before running.
- The `invalid_input` of `list_incidents` was a wrong value typed in `category`: the server said which field.

Calls in the log of the server (the identifier of the client left out):

```
2026-12-04 21:43:29 tool=create_incident        result=ok            target=NXV-000101
2026-12-04 21:46:44 tool=get_incident           result=ok            target=NXV-000101
2026-12-04 21:50:22 tool=list_incidents         result=invalid_input target=-
2026-12-04 21:51:55 tool=list_incidents         result=ok            target=-
2026-12-04 21:54:22 tool=update_incident        result=ok            target=NXV-000101
2026-12-04 21:56:16 tool=change_incident_status result=ok            target=NXV-000101
2026-12-04 22:03:23 tool=inventory_products     result=ok            target=-
2026-12-04 22:04:43 tool=inventory_products     result=read_only     target=2
2026-12-04 22:05:33 tool=inventory_products     result=ok            target=2
```

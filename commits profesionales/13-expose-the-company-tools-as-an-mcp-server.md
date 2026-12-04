Expose the company tools as an MCP server with OAuth

The support agent reached the incident manager from inside its own graph, so any
other client (another agent, another team, a partner) would have had to write
the same calls again. The company tools are now a service of their own: an MCP
server, protected with OAuth, that any authorised MCP client can discover and
use. The agent is its first client and has no other way to the tickets.

It builds on part 2 of the agent (pull request #45), which builds on #44 and
#43: merge them first, in that order.

Server (mcps/company-tools-mcp, its own uv project)
- FastMCP over Streamable HTTP, stateless. Not stdio: the clients are remote and
  several (the agent, other teams, MCP Playground), and HTTP is where bearer
  tokens apply
- OAuth with MCP Auth (mcpauth), not the helpers of FastMCP: Protected Resource
  Metadata, bearer JWTs of an external OAuth 2.1 / OIDC provider, and no start
  without one. mcpauth is pinned to 0.2.0b1: 0.1.1 has no Protected Resource
  Metadata
- Tools: get_incident, list_incidents, create_incident, update_incident,
  change_incident_status (only through PATCH /api/incidents/{id}/status) and
  inventory_products. Names, values and limits are those of the company API
- The inventory is read only: any other operation, an unknown argument or a
  tool that would write is refused with read_only, and the inventory client
  only knows how to GET
- It signs in to the API with its own account; the token of the client is never
  passed on

Security
- One permission per tool, enforced with required_scopes of MCP Auth. They act
  per HTTP request and every tool arrives at one endpoint, so the request is
  read first and handed to the check of the tool it calls. tools/list only shows
  what the token may use
- 401 for authentication, 403 for authorization, invalid_input for validation,
  each with its code; a refusal also carries a JSON-RPC error, because MCP
  clients otherwise showed "Server returned an error response"
- One log line per call (tool, client, result), never arguments or tokens
- Found while building it: on an unexpected failure the library sent internal
  details to the client and wrote the values received to the log. Both closed

Agent
- tools/tickets.py is now an MCP client (langchain-mcp-adapters) with its own
  client credentials and incidents:read only. The direct reading was removed
- Same graph, same routing rules. The ticket timeout goes from 3 s to 6 s: token,
  session, call and the server's own request are now network steps
- list_incidents takes several statuses, as the API does: "pending" tickets need
  two

Verification
- Full Python suite from a clean copy without any .env: 2539 passed, 36 skipped
  (they need PostgreSQL, Redis or Docker), 7 expected failures, none failed. The
  sales tests were not run: untouched. After the two fixes below the tests of the
  MCP server (70), of the agent (151) and of its endpoint (20) ran again: passed
- Found with the real provider (Auth0): it refuses the "resource" parameter of a
  token request. The command and the agent now ask again with "audience" alone
- Found in MCP Playground: it sends the optional fields left blank as empty text,
  and the server refused them. An empty optional input now counts as not given
- The 12 eval cases run live through the new path, with the two model calls
  replaced, took the same nodes and told the same tickets as before
- The evaluation criteria checked against the running server
- Run in MCP Playground with Auth0 and the public address of Codespaces: refused
  without a token, 6 tools discovered, one flow per tool and the inventory write
  refused with read_only (PLAYGROUND.md)
- The traces of the 12 evals recorded again with the real models, the tickets
  going through the MCP server (made-up OAuth provider): same nodes and states

Not done
- The agent was not run against Auth0 (it needs its own application with
  incidents:read only): its tests and traces use a made-up provider
- The Docker setup does not start the MCP server nor give the API its settings,
  and the image has not been rebuilt

Known limits
- The company API does not restrict these routes by role: the limit on what can
  be done with the account of the server is the server itself
- The keys of the provider are read on every request (mcpauth)
- Older than this work: many requests at once can fail on signed-in endpoints

Pull request: #46

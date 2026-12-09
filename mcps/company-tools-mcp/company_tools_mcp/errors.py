"""Why a tool call could not be done. The client receives ``{"error": code, "message": ...}`` and can act on the code."""

from __future__ import annotations

import json

from fastmcp.exceptions import ToolError

INVALID_INPUT = "invalid_input"  # the data sent is not accepted
NOT_FOUND = "not_found"  # there is no such record
CONFLICT = "conflict"  # the state of the record does not allow it
MISSING_SCOPES = "missing_required_scopes"  # the token lacks the permission (the same code MCP Auth uses)
READ_ONLY = "read_only"  # an attempt to change something that can only be read
UNKNOWN_TOOL = "unknown_tool"  # there is no tool with that name
INTERNAL = "internal_error"  # something unexpected failed in this server; no details are given
UPSTREAM_AUTH = "upstream_auth"  # the server's own account is refused by the company API
UPSTREAM_UNAVAILABLE = "upstream_unavailable"  # the company API does not answer


class CompanyToolError(ToolError):
    def __init__(self, code: str, message: str):
        super().__init__(json.dumps({"error": code, "message": message}, ensure_ascii=False))
        self.code, self.message = code, message

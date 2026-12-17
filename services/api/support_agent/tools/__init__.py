"""Tools of the support agent: live data that does not belong in the knowledge base. One tool, one job: ``tickets`` and ``inventory``.

Both only READ. ``tickets`` asks the company tools MCP server, as its client (``mcp_client.py``): the only way of the agent to the incident manager.
``inventory`` calls the service layer of the inventory manager in-process; its services are imported only when it runs.
"""

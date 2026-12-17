"""Tools of the support agent: live data that does not belong in the knowledge base. One tool, one job: ``tickets`` and ``inventory``.

Both READ the services the monorepo already has (same package, so they are called in-process through their service layer, not over HTTP): the incident
manager and the inventory manager. They never create, change or delete anything. The services of the API are imported only when a tool runs.
"""

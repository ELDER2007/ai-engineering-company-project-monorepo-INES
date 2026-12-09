"""Knowledge base domain: HTTP access to Nexova's assistant for the sales team (RAG).

This package only handles HTTP (session, request, status codes). It holds no search and no generation: the one thing it calls is
``query()`` of ``data/pipelines/rag.py``.
"""

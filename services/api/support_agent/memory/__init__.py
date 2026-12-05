"""Memory of the support agent: what it may remember (``policy``), where it is kept (``store``), how a reply to a proposal is read (``decisions``) and the
one model call that answers and proposes (``assess``). The graph is the only one that puts them together; nothing here writes to the knowledge base (RAG).
"""

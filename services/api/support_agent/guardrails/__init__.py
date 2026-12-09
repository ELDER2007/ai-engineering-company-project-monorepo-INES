"""Guardrails of the support agent, now exposed to the customers of Nexova's clients (``harness-guardrails.md``).

Four layers, none of which trusts a model to be obedient:

* ``scope``: before anything runs, what is asked is classified (support, small talk, a refusal case). Plain rules, the same answer every time.
* data: the session's client company decides which tickets and which documents are reachable; it never comes from the message (``accounts``, ``tools/tickets``,
  ``sanitize``).
* ``sanitize``: what comes back from the knowledge base is data. A sentence that reads as an instruction is removed before the model sees it.
* ``output``: the answer is checked before it leaves: no credentials, no commercial terms, no other client, nothing of the instructions.

The rules are words, so a new way of saying something may get past them: that is why the data layer and the output layer exist.
"""

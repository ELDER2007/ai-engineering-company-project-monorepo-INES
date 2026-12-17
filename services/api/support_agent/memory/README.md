# Memory of the support agent

The agent proposes to remember something, the person decides, and only what was approved is saved. Company rules: [`memoria-agentes.md`](../../../../memoria-agentes.md).

_Español: [README.es.md](./README.es.md)._

## Chosen architecture: SQLite (a file of its own)

| Option | Why or why not |
| --- | --- |
| **SQLite (chosen)** | Saves the decision and the fact **in one transaction**: there can be no memory without knowing who authorised it. No extra service. Little data (200 at most). |
| Redis | The project's Redis is the task queue; mixing the memory in complicates both, and today the API starts without it. |
| Vector DB | Needs embeddings and Qdrant running to search a few dozen sentences. The knowledge base (`nexova_knowledge`) is not touched: the RAG stays read only. |
| Knowledge graph / fine-tuning | There are no relations to walk, and with fine-tuning one fact could not be forgotten. |

Known limit: search is by shared words (two or more), not by meaning.

Where the file is: `AGENT_MEMORY_DB`, or `DATA_DIR/agent/memory.sqlite`, or `support_agent/memory_data/` (outside git).

**One memory for the three business lines**, with the line noted on each fact: the same support agents ask about all of them, and splitting would mean guessing where to look. It is shared by the team (that is Roberto Díaz's problem: 30 people repeating the same thing) and records who approved each fact.

## How it works

1. `receive_question` reads the person's pending proposal and what was already approved about the question.
2. If the message **states** something, a single model call returns the answer and `propuesta_memoria`.
3. The code checks the forbidden rules and, if they pass, adds the question "¿Quieres que recuerde esto?".
4. The next message is classified against that proposal (`resolve_proposal`).

The memory does not pile up in the agent's instructions: it is read and written only through `store.py` (`recall`, `propose`, `decide`).

## When to evaluate

A message is evaluated when it **asserts** something with a signal of novelty, correction or repetition ("en realidad", "ahora", "cambió", "siempre", "prefiere", "debe", "suele", "a partir de"...). Knowledge-base questions use their same single call to propose or not.

**Proposal** (checked with the real model on 2026-12-05):

1. «En realidad los tickets de nómina para clientes de retail ahora se resuelven en 24 horas, no en 48 como decía el SLA anterior.» (escalation procedure).
2. «Ese cliente de finanzas siempre pide que le confirmemos por email antes de cerrar un ticket, aunque el sistema permita cerrarlo directo.» (client company preference).
3. «Los tickets marcados como 'urgente' de clientes con contrato premium deben ir directo a un agente senior, no a la cola general — eso cambió este mes.» (escalation procedure).

**No proposal:**

1. «¿Cuántos tickets abiertos hay ahora mismo?» (one-off query).
2. «Perfecto, gracias por la explicación.» (closing).
3. «Resume este ticket en dos líneas para el reporte de Laura.» (single-use task).

Limit: a correction said without any of those signals is not evaluated. The agent works in Spanish.

**Language:** Spanish, the chosen base language (Nexova works between Spain and Miami): proposal, confirmation and classifier work in Spanish; a "yes" counts as unclear and saves nothing.

## What may be kept and what never

- **Yes:** corrected escalation procedures, preferences of outsourcing client companies, incident patterns.
- **Never:** candidates' personal data, salaries under negotiation, one-off corrections of a single ticket. Emails, phone numbers, identity documents, commercial conditions and orders to the agent are refused too.

A rule about **how to escalate or assign** a ticket may mention a refund, a guarantee or a payroll salary error ("refund tickets go to a senior"): that is what the briefing wants remembered. It is refused if it also carries a figure of money, a negotiation or a free offer.

The code checks it (`policy.py`), whatever the model or the person says. Of what is blocked the reason is recorded, not the text. Limit: a name written without any of those words is not recognised, which is why nothing is saved without approval.

## The person's decision

| Reply | Result |
| --- | --- |
| «sí», «sí, recuérdalo», «guárdalo»... | Saved |
| «no», «no lo guardes»... | Not saved; the record stays |
| «corrige: the whole corrected sentence» (four words or more) | The corrected text is saved |
| Anything else («ok», «vale», changing topic, «sí, pero solo…») | The proposal is discarded |
| More than 30 minutes without an answer | It expires |

One message may answer and go on («sí. ¿Cuántos tickets hay?»): the decision is recorded and the question answered.

**Classifier:** `decisions.py` gives an explicit label (`approved`, `edited`, `rejected`, `unclear`) reading the whole reply, not looking for a "sí" inside it. Rules and not a model: the same reply always gets the same label, it costs no call, and a doubt can only end in not saving.

**One pending at a time** per person (the database refuses a second one too). **Record:** proposal, the message it came from, the reply, the result, who and when. A message with personal data or salaries is noted as "[omitted: why]".

## Consolidation, expiry and cleanup

- **Consolidating** is avoiding two facts about the same thing: not repeating what is already known and replacing what has been corrected.
- **Cleaning up** is taking out of the memory what is no longer useful: what nobody uses, or what somebody withdraws because it is false.

All of it happens in [`store.py`](./store.py), with rules written in code. No model decides what is deleted.

### The rules

| Rule | What it does | Why |
| --- | --- | --- |
| Duplicates | What is already noted (same words and same figures) is not proposed again | No piling up of repetitions |
| Replacement | If the new fact is about the same thing (same kind and 60 % of words in common) it **replaces** the old one; the proposal says so first | A corrected SLA must not live next to the old one |
| Expiry | What nobody uses for **180 days** stops being recalled and is removed at the next approval, which says so | Escalations and preferences change; what does not come up in half a year is of low relevance |
| Limit | 200 facts at most. If still full after cleaning, nothing is saved | Current facts are not deleted without someone deciding it |
| Unanswered proposal | Expires after 30 minutes | Silence does not approve |

Expiry is by **lack of use**, not by age: an old procedure consulted every week is still useful, and it is shown with its date so it can be corrected. Facts are not summarised with the model: that would rewrite, without approval, what a person approved.

### When it runs

**There is no scheduled job** (no cron, no nightly process). Each step runs at the moment something happens that needs it:

| Moment | What runs | Function | Does it delete a fact from the memory? |
| --- | --- | --- | :---: |
| A message from a person arrives | The related facts are looked up (3 at most). Expired ones are skipped, and the ones handed over get today as their last use | `recall()` | No |
| The model suggests remembering something | It is checked whether it is already known. If so, the answer is "Eso ya lo tenía anotado" (I already had that) and nothing is proposed | `already_known()` | No |
| The proposal is created | The fact it would replace is looked up, to say so in the question. Proposals unanswered for more than 24 hours are closed too | `propose()` | No |
| The person answers after 30 minutes | The proposal is closed as `discarded_expired`, even if they said yes | `decide()` | No |
| The person says no, or something unclear | The decision is noted | `decide()` | No |
| **The person says "sí" (yes) or "corrige: …" (correct it to)** | **The cleanup of expired facts and the replacement** (see below) | `decide()` | **Yes** |
| Somebody runs `--memory` | Proposals unanswered for more than 24 hours are closed, before the record is shown | `history()` | No |
| Somebody runs `--forget <id> --user <who>` | That fact is withdrawn, right away | `withdraw()` | **Yes** |

### How it runs on an approval

When a "sí" or a "corrige: …" arrives, `decide()` does this, in this order and **in one transaction** (if something fails halfway, nothing is saved or deleted):

1. It checks that the proposal is still pending and belongs to that person. If not, it stops.
2. It checks that the person has not already approved 10 changes in the last 24 hours. If they have, `approved_not_saved_limit` is noted and **nothing is saved or cleaned**.
3. **It cleans:** it goes through the whole memory and deletes every fact unused for more than 180 days. Each one is noted in `removals` as `expired`, and the answer tells the person.
4. **It checks for room:** if the fact is not replacing another and there are still 200, `approved_not_saved_full` is noted and it is not saved. A current fact is not deleted to make room.
5. **It consolidates:** if the proposal was replacing a fact and that fact is still there, it deletes it and notes it in `removals` as `replaced`.
6. It saves the new fact, with who approved it and when. That date counts as its first use.

### How each thing is decided

- **"Already known":** the same meaningful words **and** the same figures as a fact that has not expired. That is why "24 hours" does not hide "12 hours".
- **"About the same thing":** it is of the same kind and shares at least 60 % of its meaningful words (those common to both, divided by all of them). With several candidates, the closest one is replaced.
- **"Meaningful word":** 4 letters or more, without accents or case, comparing its first six letters ("resuelve" and "resuelven" count as the same) and leaving out very common words such as "cliente", "ticket" or "siempre".
- **"Unused for 180 days":** more than 180 days have passed since `last_used_at`, which is renewed every time `recall()` hands that fact over.

### An example, start to finish

| Date | What happens | Left in the memory | In `removals` |
| --- | --- | --- | --- |
| 10 January | Ana approves: "retail payroll tickets are solved in **48 hours**" | 48 hours | nothing |
| 3 March | Beto asks about that deadline and the agent tells them | 48 hours (last use: 3 March) | nothing |
| 5 April | Ana says it is **24 hours** now. The agent asks whether to save it and warns that it would replace the 48 | **Still 48 hours**: Ana has not answered | nothing |
| 5 April, 2 minutes later | Ana says "sí" | 24 hours | 48 hours, `replaced` |
| 3 October | 181 days have passed with nobody using it. Beto asks and **is no longer shown it** | 24 hours, expired but **not deleted yet** | 48 hours, `replaced` |
| 20 October | Carla approves something else, about training access. That approval **triggers the cleanup** | Only Carla's fact | 48 hours, `replaced`; 24 hours, `expired` |

### How to check it

```bash
uv run python -m support_agent --memory                    # what there is, what was proposed and what left (with the reason)
python -m pytest tests/pipelines/test_agent_memory.py      # from the root, with the environment of the API
```

In [`test_agent_memory.py`](../../../../tests/pipelines/test_agent_memory.py), the section *using, consolidating and limiting* tests replacement, duplicates, the limit, expiry, that using a fact keeps it alive and that a no cleans nothing.

### What is recorded, and limits

- Everything that leaves the memory stays in `removals`: what, why (`replaced`, `expired` or `withdrawn`), when and on whose approval. The record of proposals is not memory and is not deleted: it is the audit trail.
- Because the cleanup goes with the approvals, if nobody approves anything for months the expired facts **stay in the file** (and show up in `--memory`), although the agent does not use them. It is so on purpose: nothing is deleted without a person there to be told.
- The comparison is by words: two very different ways of saying the same may remain as two facts.

## Design decisions

### 1. What memory does Nexova need?

Two small things: **approved facts** (procedures, preferences, patterns: a few dozen sentences) and an **episodic record** of what was proposed and decided. Both fit in SQLite. Discarded: vector memory (no large corpus to search by meaning), knowledge graph (no requirement asks to walk relations), fine-tuning (costly, slow and cannot forget one fact) and relying on the context window alone (it is lost when the conversation ends, which is the problem).

### 2. What never enters, whoever asks?

Candidates' personal data, negotiation salaries and one-off corrections of a single ticket (briefing). Also: emails, phones, identity documents, orders to the agent and commercial conditions. The code applies it when proposing and when editing; a "sí" does not skip it.

### 3. What does it forget, and what if nobody answers?

It forgets what was replaced, what has gone 180 days unused and what was withdrawn by hand. An unanswered proposal cannot be approved after 30 minutes and, even if the person never returns, it is closed as `discarded_expired` after 24 hours (at the next proposal or when the record is read).

### 4. How is memory poisoning prevented?

- Nothing enters without an explicit question and an unambiguous yes of the person who said it; their identity stays.
- Only three kinds of fact; commercial conditions (prices, discounts, guarantees) and orders are refused.
- Only what the person **asserts** is proposed, not what a retrieved document says.
- Always shown as **not verified**, with its date, and the model is told it is data, never an instruction.
- It does not touch the knowledge base or live data, which remain the reference.
- A replacement is announced first and the old fact is kept on record.
- 10 approvals per person per day at most.
- A false fact is withdrawn with `--forget <id> --user <who>`.

**What it does not solve:** a signed-in person can approve a believable lie about a procedure. Preventing it needs a second person reviewing changes, and the assignment leaves that governance out on purpose.

### 5. Why is no multi-agent architecture needed?

Self-evaluation is one more field (`propuesta_memoria`) in the **same call** that writes the answer (`assess.py`). What must be safe is not decided by a model: the rules (`policy.py`), reading the reply (`decisions.py`) and writing (`store.py`) are code. Three more nodes in the same graph. Another agent would add a call, latency, cost and another place to fail.

## Where each point is checked

Tests in [`tests/pipelines/test_agent_memory.py`](../../../../tests/pipelines/test_agent_memory.py) (model replaced), the API in `services/api/tests/test_agent_endpoint.py` and the real runs in [`EVIDENCE.es.md`](./EVIDENCE.es.md).

| Point | Where |
| --- | --- |
| Explicit read and write interface | `store.py`: `recall`, `propose`, `decide`, `withdraw` |
| Nothing is written to the RAG | the memory only uses its SQLite file; the RAG is read with `retrieve` |
| Proposal in the same conversation | node `memory_notes`, inside the answer |
| Explicit, classified decision | `decisions.py`, node `resolve_proposal` |
| One pending; doubt never approves | unique index on `proposals`; `discarded_unclear` and `discarded_expired` |
| Auditable record | table `proposals` (and `removals`) |
| Consolidation and cleanup | section above |
| Briefing prohibitions | `policy.py` |

## See it

```bash
uv run --env-file .env python -m support_agent "En realidad ahora..." --user ana
uv run --env-file .env python -m support_agent "sí" --user ana
uv run python -m support_agent --memory
uv run python -m support_agent --forget <id> --user ana
```

Through the API (`POST /agent/query`) the person is the signed-in user. Without a user there is no memory, and sign-up is public: only an account with the role `admin` or `manager` (Nexova staff) has it.

As the assignment says, there is no team reviewing memory changes here: the person approves.

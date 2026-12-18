# `services` folder

This folder contains **all the backend services** (APIs and background workers) related to the company for the cross-functional AI Engineering project.

Each subfolder inside `services/` must correspond to **one specific service** (for example: `admin-api`, `data-processor-worker`) and include its own technical and functional documentation.

- **Main purpose**: to centralize all the backend logic, APIs, and queue consumers that support the company's use cases.
- **Recommendation**: document in this file (or in sub-READMEs) the services you add, their objective, the technology used, and how to run them.

## Qdrant: the vector database of the knowledge base (RAG)

[Qdrant](https://qdrant.tech/) keeps the fragments of Nexova's documents as vectors, to find them by meaning. It is a service of the root [`docker-compose.yml`](../docker-compose.yml), and its Python client (`qdrant-client`) is a dependency of [`services/api`](./api/pyproject.toml), declared both in `pyproject.toml` / `uv.lock` and in `requirements.txt` (what the Docker image installs).

```bash
docker compose up -d qdrant     # only Qdrant; web panel: http://localhost:6333/dashboard
docker compose stop qdrant      # stops it; the index is kept in the volume qdrant-data
```

- **Address:** `QDRANT_URL`. On your machine `http://localhost:6333` (see [`api/.env.example`](./api/.env.example)); inside Docker the API gets `http://qdrant:6333`.
- **No password**, so its port is published on `127.0.0.1` only. It must not be exposed to the internet as it is.
- **Version:** the image is pinned to the same minor version as the client. Change both together.
- The API does not depend on it to start, and it sends no usage statistics.

> _Spanish version: [README.es.md](./README.es.md)._

# Carpeta `services`

Esta carpeta contiene **todos los servicios backend** (APIs y workers en segundo plano) relacionados con la compañía para el proyecto transversal de AI Engineering.

Cada subcarpeta dentro de `services/` debe corresponder a **un servicio concreto** (por ejemplo `admin-api`, `data-processor-worker`) e incluir su propia documentación técnica y funcional.

- **Propósito principal**: centralizar toda la lógica backend, APIs y consumidores de colas que dan soporte a los casos de uso de la compañía.
- **Recomendación**: documenta en este archivo (o en sub-READMEs) los servicios que vayas añadiendo, su objetivo, tecnología usada y cómo ejecutarlos.

## Qdrant: la base de datos vectorial de la base de conocimiento (RAG)

[Qdrant](https://qdrant.tech/) guarda los fragmentos de los documentos de Nexova como vectores, para encontrarlos por su significado. Es un servicio del [`docker-compose.yml`](../docker-compose.yml) de la raíz, y su cliente de Python (`qdrant-client`) es una dependencia de [`services/api`](./api/pyproject.toml), declarada tanto en `pyproject.toml` / `uv.lock` como en `requirements.txt` (lo que instala la imagen Docker).

```bash
docker compose up -d qdrant     # solo Qdrant; panel web: http://localhost:6333/dashboard
docker compose stop qdrant      # lo detiene; el índice se conserva en el volumen qdrant-data
```

- **Dirección:** `QDRANT_URL`. En tu máquina `http://localhost:6333` (ver [`api/.env.example`](./api/.env.example)); dentro de Docker la API recibe `http://qdrant:6333`.
- **No tiene contraseña**, así que su puerto se publica solo en `127.0.0.1`. Tal como está no se debe exponer a internet.
- **Versión:** la imagen está fijada a la misma versión menor que el cliente. Se cambian juntas.
- La API no depende de él para arrancar, y no envía estadísticas de uso.

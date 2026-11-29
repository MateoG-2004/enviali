# Certificación de Entrega — Entrega 3: Comunicación síncrona y asíncrona

**Módulo 3 — Comunicación y sincronización en sistemas distribuidos (Vista de Procesos)**  
*Canal síncrono REST HTTP, canal asíncrono Redis Pub/Sub hacia réplicas SQLite aisladas por tienda y resolución demostrable de concurrencia mediante Control Optimista (`HTTP 409 Conflict`).*

---

## Datos generales

| Campo | Valor |
|---|---|
| **Grupo N°** | 10 |
| **Integrantes** | Guillermo Gabriel Gimenez (`@gabexe`, Leg. `179794` — Lead M3) · Mateo Agustin Gomes (`@MateoG-2004`, Leg. `177320` — Reviewer / QA M3) |
| **Temática** | Logística y tracking de envíos (Temática #9) — *Enviali S.R.L.* |
| **Dominio / Repositorio** | https://github.com/MateoG-2004/enviali (Portal público gratuito: https://enviali.vercel.app) |
| **Área / Sector empresarial** | Movilidad y logística · E-commerce y última milla |
| **Tag / Release de esta entrega** | `v3-comunicacion` |
| **Fecha de entrega** | 29/11/2026 |

---

## Checklist de la entrega (Auditoría QA en segunda máquina — Mateo Gomes)

| Requisito de la entrega | Cumple | Justificación breve / evidencia |
|---|---|---|
| Hay un canal de comunicación síncrono funcionando entre componentes (ej. REST/gRPC). | [x] Sí | Endpoints REST HTTP en FastAPI sobre `central` (`POST /api/v1/cotizar`, `POST /api/v1/envios`, `GET /api/v1/envios/{tracking_code}`, `PATCH /api/v1/envios/{tracking_code}/estado`), consumidos síncronamente vía `httpx` por `tienda-1` / `tienda-2` (`POST /checkout` → `201 Created`, o `503` si Central cae) y por `portal-web` (`/acciones/*`). |
| Hay un canal de comunicación asíncrono funcionando entre componentes (ej. cola de mensajes). | [x] Sí | Broker **Redis Pub/Sub** (`redis:7-alpine`, canal `enviali:eventos:envios`) configurado en [`docker-compose.yml`](https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml). `central` publica cada alta y transición de estado y los workers `redis.asyncio` en `tienda-1` y `tienda-2` actualizan su tabla `tracking_replicas` en SQLite con filtro por `tienda_id` e idempotencia (`incoming_version > version_central`). |
| Está justificado por qué se usó cada semántica en cada punto del sistema. | [x] Sí | Justificado en [`informe-comunicacion.md`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-3/informe-comunicacion.md): **REST síncrono** donde el checkout y el cambio de estado exigen confirmación inmediata (cotización, `tracking_code` y detección inmediata de conflictos `409`), frente a **Redis Pub/Sub asíncrono** para difundir tracking hacia las réplicas locales desacoplando disponibilidad y combinando entrega con deduplicación idempotente por `event_id` y reloj lógico `version` (*efectivamente una vez* a nivel de estado). |
| Se identificó un caso de concurrencia concreto (ej. dos escrituras simultáneas sobre el mismo recurso). | [x] Sí | Dos actualizaciones simultáneas de estado sobre el mismo envío (por ejemplo, confirmación simultánea de `TIENDA` y `CHOFER`) partiendo desde la misma `version_esperada = 1` en `CREADO` hacia `DESPACHADO_TIENDA`, evitando pérdidas de actualización (*lost update*) y duplicación de historial. |
| Ese caso de concurrencia está resuelto y la solución puede demostrarse (no solo descripta). | [x] Sí | Resuelto mediante **Control Optimista por Versión** en PostgreSQL (`UPDATE envios SET ... version = version + 1 WHERE tracking_code = :code AND version = :version_esperada` en [`services/central/app.py`](https://github.com/MateoG-2004/enviali/blob/main/services/central/app.py)). Verificado por `tests/test_concurrencia.py` (`2 passed`) y en vivo contra los 6 contenedores vía `POST /acciones/probar-concurrencia`: una petición gana (`200 OK`, `version = 2`) y la simultánea recibe **`HTTP 409 Conflict`** (`error: "version_conflict"`). |

---

## Verificaciones adicionales de QA (Sprint 3 — Reproducibilidad desde cero)

- [x] **Reproducibilidad limpia en segunda máquina (`29/11/2026` · Docker `29.1.3` / Docker Compose `2.40.3`):** ejecución de `git pull origin main` (`bb5e127`) + `docker compose down -v && docker compose up --build -d` con los **6 contenedores activos** en `enviali-net` (`postgres-central` `healthy`, `redis` `healthy`, `central`, `tienda-1`, `tienda-2`, `portal-web`).
- [x] **Suites de pruebas automatizadas (`18 passed`):**
  - `docker compose exec -T central python -m pytest -v` → `7 passed` (`0.99s`)
  - `docker compose exec -T central python -m pytest -v -s tests/test_concurrencia.py` → `2 passed` (`0.69s`)
  - `docker compose exec -T tienda-1 python -m pytest -v` → `5 passed` (`0.87s`)
  - `docker compose exec -T portal-web python -m pytest -v` → `6 passed` (`0.35s`)
- [x] **Flujo E2E verificado en vivo (PostgreSQL + Redis Pub/Sub + SQLite):**
  - `POST http://localhost:8001/checkout` → `HTTP 201` (`ENV-0A1B292E`, `version: 1`, `estado: "CREADO"`).
  - `POST /acciones/probar-concurrencia` (`version_esperada=1`) → `TIENDA: 200 OK` (`DESPACHADO_TIENDA`, `version: 2`) + `CHOFER: 409 Conflict`.
  - `GET http://localhost:8001/replica/tracking/ENV-0A1B292E` → `HTTP 200` (`version_central: 2` sincronizado por Redis Pub/Sub); `GET http://localhost:8002/replica/tracking/ENV-0A1B292E` → `HTTP 404` (aislamiento entre tiendas).
  - Resiliencia con `docker compose stop central`: `tienda-1` y `/partials/tracking` mantuvieron `HTTP 200` sirviendo la réplica SQLite local mientras Central figuró `DOWN`, recuperando tras `docker compose start central`.
- [x] **Portal público en vivo (\$0):** verificación directa tras el merge de `#33` (`bec8a8e`) de `https://enviali.vercel.app/` (`HTTP 200`, flujo M3 con checkout, botón de colisión concurrente y tracking) y `/health` (`HTTP 200`, `{"status":"ok","service":"portal-web","hostname":"169.254.25.89"}`).
- [x] **Alcance incremental y reglas del repositorio:** cero código adelantado de M4–M6 (`nginx`, `JWT` y `pybreaker` permanecen planificados para Sprints 4–6), documentación en Markdown puro (sin archivos Word), y auditoría limpia sin referencias prohibidas en código ni en `docs/entrega-3/`.
- [x] **Trazabilidad GitHub Flow y releases previos:** PRs [`#30`](https://github.com/MateoG-2004/enviali/pull/30) (`#25`), [`#31`](https://github.com/MateoG-2004/enviali/pull/31) (`#26`), [`#32`](https://github.com/MateoG-2004/enviali/pull/32) (`#27`) y [`#33`](https://github.com/MateoG-2004/enviali/pull/33) (`#28`) revisados y mergeados en `main`; releases certificados previos [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto), [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) y [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura).

---

## Evidencia adicional (Links en GitHub y Vercel)

- **Carpeta de Entrega 3:** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-3
- **Informe de Comunicación y Sincronización (M3):** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-3/informe-comunicacion.md
- **Guía paso a paso y test de concurrencia en `README.md`:** https://github.com/MateoG-2004/enviali/blob/main/README.md
- **Orquestación de 6 contenedores (`docker-compose.yml`):** https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml
- **Microservicios y tests:** [`services/central/`](https://github.com/MateoG-2004/enviali/tree/main/services/central) (`test_concurrencia.py`) · [`services/ecommerce/`](https://github.com/MateoG-2004/enviali/tree/main/services/ecommerce) · [`portal_web/`](https://github.com/MateoG-2004/enviali/tree/main/portal_web)
- **Portal público desplegado (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

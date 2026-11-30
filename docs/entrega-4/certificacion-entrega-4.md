# Certificación de Entrega — Entrega 4: Contratos de interfaz y descubrimiento de servicios

**Módulo 4 — Middleware y componentes distribuidos (Vista de Desarrollo)**  
*Contratos explícitos OpenAPI 3.1 + Pydantic v2 (`contracts/`), API Gateway unificado en Nginx (`:8090` con DNS dinámico `127.0.0.11`), Service Registry dinámico en Redis con heartbeat/TTL (`15s`), descubrimiento server-side + client-side y sondas diferenciadas `/health/live` vs. `/health/ready`.*

---

## Datos generales

| Campo | Valor |
|---|---|
| **Grupo N°** | 10 |
| **Integrantes** | Mateo Agustin Gomes (`@MateoG-2004`, Leg. `177320` — Lead M4) · Guillermo Gabriel Gimenez (`@gabexe`, Leg. `179794` — Reviewer / QA M4) |
| **Temática** | Logística y tracking de envíos (Temática #9) — *Enviali S.R.L.* |
| **Dominio / Repositorio** | https://github.com/MateoG-2004/enviali (Portal público gratuito: https://enviali.vercel.app) |
| **Área / Sector empresarial** | Movilidad y logística · E-commerce y última milla |
| **Tag / Release de esta entrega** | `v4-middleware` |
| **Fecha de entrega** | 29/11/2026 |

---

## Checklist de la entrega (Auditoría QA en segunda máquina — Guillermo Gimenez)

| Requisito de la entrega | Cumple | Justificación breve / evidencia |
|---|---|---|
| Los contratos de interfaz (API REST) entre componentes están documentados formalmente. | [x] Sí | Especificación **OpenAPI 3.1** (`0.4.0`) generada desde modelos Pydantic v2 (`response_model`, códigos `400`/`404`/`409`/`422`/`503` y `OPENAPI_TAGS`) en [`services/central/app.py`](https://github.com/MateoG-2004/enviali/blob/main/services/central/app.py) y [`services/ecommerce/app.py`](https://github.com/MateoG-2004/enviali/blob/main/services/ecommerce/app.py), exportada en [`contracts/central-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/central-openapi.json) (`10` paths) y [`contracts/ecommerce-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/ecommerce-openapi.json) (`9` paths), y servida por Swagger UI / JSON vía Gateway Nginx (`:8090/docs`, `:8090/openapi.json`, `:8090/tienda-1/openapi.json`, `:8090/tienda-2/openapi.json`). |
| Cada componente puede modificarse internamente sin romper el contrato hacia los demás. | [x] Sí | El almacenamiento interno (**PostgreSQL 16** en `central`, **SQLite** aislado por volumen en `tienda-1`/`tienda-2`) y la resolución interna quedan encapsulados detrás de los esquemas públicos `/api/v1/...`. La evolución M4 preservó compatibilidad hacia atrás (`discovery_source` opcional con default en `CheckoutResponse`, `/health` intacto junto a `/health/live` y `/health/ready`). |
| Hay un mecanismo de descubrimiento de servicios implementado (aunque sea simplificado). | [x] Sí | Combinación complementaria de **Server-Side Discovery** vía API Gateway **Nginx** ([`infra/nginx/nginx.conf`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/nginx.conf) con `resolver 127.0.0.11 valid=10s ipv6=off;` y upstreams por variable) y **Client-Side Discovery + Service Registry en Redis** (`enviali:registry:*` con heartbeat condicional cada `5s`, TTL `15s`, `SCAN` + `TTL` en `GET /api/v1/registry` y `resolve_central_url` con fallback determinista en `ecommerce`). |
| El desacople está verificado: no depende de que los integrantes se hayan puesto de acuerdo informalmente. | [x] Sí | Validación automatizada en [`services/central/tests/test_contratos_registry.py`](https://github.com/MateoG-2004/enviali/blob/main/services/central/tests/test_contratos_registry.py) y [`services/ecommerce/tests/test_contratos_discovery.py`](https://github.com/MateoG-2004/enviali/blob/main/services/ecommerce/tests/test_contratos_discovery.py): paridad exacta `app.openapi() == contracts/*.json`, rechazo estricto `HTTP 422` ante payloads inválidos, separación `live`/`ready` ante fallas de BD y pruebas unitarias de discovery/fallback; confirmado también en vivo contra `:8090` (`OPENAPI_PARITY_OK: 10 central paths, 9 ecommerce paths`). |

---

## Verificaciones adicionales de QA (Sprint 4 — Reproducibilidad desde cero)

- [x] **Reproducibilidad limpia en segunda máquina (`29/11/2026` · Docker `29.9.2` / Docker Compose `5.6.1`):** ejecución de `git pull origin main` (`6ca27fb`) + `docker compose down -v && docker compose up --build -d` con los **7 contenedores activos** en `enviali-net` (`postgres-central` `healthy`, `redis` `healthy`, `central`, `tienda-1`, `tienda-2`, `gateway` `:8090`, `portal-web` `:8080`).
- [x] **Suites de pruebas automatizadas (`27 passed`):**
  - `docker compose exec -T central python -m pytest -v` → `10 passed` (`2.79s`, incluye `test_central.py`, `test_concurrencia.py` y `test_contratos_registry.py`)
  - `docker compose exec -T tienda-1 python -m pytest -v` → `9 passed` (`1.90s`, incluye `test_ecommerce.py` y `test_contratos_discovery.py`)
  - `docker compose exec -T portal-web python -m pytest -v` → `8 passed` (`0.33s`, incluye pruebas de `/partials/registry` y fallback con `GATEWAY_URL`)
- [x] **Ciclo de vida real del Service Registry, Discovery y Autonomía:**
  - `GET http://localhost:8090/gateway/health` → `HTTP 200`; `GET http://localhost:8000/health/live` y `/health/ready` diferenciados (`alive` sin BD vs. `ready` con PostgreSQL/SQLite).
  - `GET http://localhost:8090/api/v1/registry` → `total: 3` (`central`, `tienda-1`, `tienda-2` en `status: "ready"`, `ttl_seconds` `13`–`14`).
  - Deregistro ordenado (`docker compose stop tienda-2` → `HTTP 404` inmediato) y expiración automática por TTL ante caída abrupta (`docker compose kill -s SIGKILL tienda-2` conservó `ttl_seconds: 10` y expiró a `HTTP 404` tras >15s, re-registrándose al reiniciar `tienda-2`).
  - Checkout completo vía Gateway (`POST http://localhost:8090/tienda-1/checkout` → `HTTP 201`, `ENV-A7BB0948`, **`discovery_source: "redis_registry"`**), colisión `200`/`409`, réplica SQLite `tienda-1` (`HTTP 200`, `version_central: 2`) vs. aislamiento `tienda-2` (`HTTP 404`), y autonomía verificada al detener `central` (`:8090/gateway/health`, `:8090/tienda-1/health`, `:8090/tienda-1/replica/tracking/ENV-A7BB0948` y `:8080/partials/registry` en `HTTP 200`).
- [x] **Portal público en vivo (\$0 · Vercel Hobby tras merge `#43` `3bbf88e`):**
  - `GET https://enviali.vercel.app/` → **`HTTP 200`** (UI M2–M4 activa con `Service Registry`, `/partials/registry` y enlaces OpenAPI `:8090/docs`).
  - `GET https://enviali.vercel.app/partials/registry` → **`HTTP 200`** (degradación limpia: `Service Registry no disponible (HTTP 503)` / `Degradado · ConnectError`).
  - `GET https://enviali.vercel.app/health` → **`HTTP 200`** (`{"status":"ok","service":"portal-web","hostname":"169.254.71.15"}`).
- [x] **Alcance incremental y reglas del repositorio:** cero código adelantado de M5–M6 (`JWT`, validación OTP obligatoria y TLS autofirmado quedan para M5; `pybreaker`, Retry/Caché Redis, `--scale central=3` y Locust para M6), documentación en Markdown puro (sin `.docx`) y auditoría limpia de cero referencias prohibidas en código, contratos y `docs/entrega-4/`.
- [x] **Trazabilidad GitHub Flow y releases previos:** PRs [`#40`](https://github.com/MateoG-2004/enviali/pull/40) (`#35`), [`#41`](https://github.com/MateoG-2004/enviali/pull/41) (`#36`), [`#42`](https://github.com/MateoG-2004/enviali/pull/42) (`#37`) y [`#43`](https://github.com/MateoG-2004/enviali/pull/43) (`#38`) revisados y mergeados en `main`; releases certificados previos [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto), [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura), [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura) y [`v3-comunicacion`](https://github.com/MateoG-2004/enviali/releases/tag/v3-comunicacion).

---

## Evidencia adicional (Links en GitHub y Vercel)

- **Carpeta de Entrega 4:** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-4
- **Informe de Middleware, Contratos y Service Discovery (M4):** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-4/informe-middleware.md
- **Contratos OpenAPI 3.1 formales (`contracts/`):** [`central-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/central-openapi.json) · [`ecommerce-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/ecommerce-openapi.json)
- **API Gateway Nginx y orquestación de 7 contenedores:** [`infra/nginx/nginx.conf`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/nginx.conf) · [`docker-compose.yml`](https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml) · [`README.md`](https://github.com/MateoG-2004/enviali/blob/main/README.md)
- **Microservicios y tests:** [`services/central/`](https://github.com/MateoG-2004/enviali/tree/main/services/central) (`test_contratos_registry.py`) · [`services/ecommerce/`](https://github.com/MateoG-2004/enviali/tree/main/services/ecommerce) (`test_contratos_discovery.py`) · [`portal_web/`](https://github.com/MateoG-2004/enviali/tree/main/portal_web)
- **Documentación interactiva Swagger / OpenAPI (local vía Gateway):** http://localhost:8090/docs *(y JSON en `/openapi.json` / `/tienda-1/openapi.json` / `/tienda-2/openapi.json`)*
- **Portal público desplegado (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

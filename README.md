# Enviali — Plataforma Distribuida de Logística y Tracking de Envíos

Proyecto Final de **Programación Distribuida y Componentes** (Grupo N° 10 · Temática #9).

Enviali es una plataforma distribuida para centralizar la cotización de envíos (peso volumétrico vs. peso real y zonas geográficas) y el seguimiento de despachos para múltiples tiendas e-commerce, manteniendo la consulta de tracking operativa mediante réplicas locales ante caídas del nodo central y validando entregas con doble check en depósito y código OTP/PIN de 4 dígitos.

- **Portal Web Público (Vercel Hobby · \$0):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

---

## Integrantes y Roles

| Integrante | Legajo | Rol en Sprint 4 (M4) | Rotación Lead / Reviewer |
|---|---|---|---|
| **Mateo Agustin Gomes** | `177320` | Lead Developer (M4) | Lead en M2, M4 y M6 · Reviewer en M1, M3 y M5 |
| **Guillermo Gabriel Gimenez** | `179794` | Reviewer / QA (M4) | Lead en M1, M3 y M5 · Reviewer en M2, M4 y M6 |

---

## Propuesta de Arquitectura (100% Gratuita · Python-First)

Toda la solución utiliza herramientas gratuitas (**\$0**) y un stack unificado en **Python + FastAPI**:

- **Portal web público (`https://enviali.vercel.app`):** **FastAPI + Jinja2 + CSS por CDN + HTMX/JS mínimo** desplegado en **Vercel Hobby** (`Root Directory = portal_web`, HTTPS gratuito sin dominio `.com` pago). Integra monitor M2 (`/`, `/partials/nodos`, `/health`), flujo M3 (checkout REST síncrono, avance de estado, prueba de colisión `409 Conflict` y comparativa Central vs. SQLite) y en M4 visor del **Service Registry** (`/partials/registry`), sondas `live + ready` y accesos directos a contratos OpenAPI.
- **Nodos distribuidos (Docker Compose — red `enviali-net`):**
  - **API Gateway (`gateway`):** **Nginx (`nginx:1.27-alpine`, `${GATEWAY_PORT:-8090}:80`, `infra/nginx/nginx.conf`)** con resolución DNS dinámica (`127.0.0.11`) sin `depends_on` bloqueante; unifica `/api/v1/`, `/docs`, `/openapi.json`, `/central/`, `/tienda-1/`, `/tienda-2/` y `/gateway/health`.
  - **Nodo Central (`central`):** API FastAPI `0.4.0` (`services/central/`, contrato formal en `contracts/central-openapi.json`) + **PostgreSQL 16** (`postgres-central`, volumen `postgres_central_data`). Expone cotización (`/api/v1/cotizar`), envíos y control optimista (`/api/v1/envios/{tracking_code}/estado` → `409 Conflict`), sondas `/health/live` vs. `/health/ready`, autorregistro en Redis y discovery (`/api/v1/registry`).
  - **Broker y Service Registry (`redis`):** `redis:7-alpine` operando simultáneamente el canal Pub/Sub `enviali:eventos:envios` y el registro dinámico `enviali:registry:*` (heartbeat `5s`, expiración TTL `15s`).
  - **Nodos E-commerce (`tienda-1`, `tienda-2`):** Contenedores independientes (`services/ecommerce/`, imagen `enviali-ecommerce:local`, contrato en `contracts/ecommerce-openapi.json`) con **SQLite** aislado por volumen (`tienda1_data`, `tienda2_data`), descubrimiento *client-side* de `central` vía Redis Registry con fallback seguro (`POST /checkout`), worker `redis.asyncio` idempotente, sondas `/health/live` vs. `/health/ready` y lectura local `/replica/tracking/{tracking_code}` sin `depends_on` respecto de `central`.
  - **Evolución incremental (M5–M6):** **JWT + OTP/PIN + TLS autofirmado en Nginx** (M5) y **Circuit Breaker (`pybreaker`) + Retry/Caché Redis + escalado `--scale central=3` + Locust** (M6).
- **Exposición pública en demos:** **Cloudflare Tunnel (`cloudflared`)** gratuito con HTTPS para conectar el portal en Vercel con los contenedores Docker locales sin contratar VPS ni dominio pago.

### Diagrama General del Sistema

```mermaid
flowchart LR
    subgraph Publico["Capa Pública Gratuita (HTTPS)"]
        C["Compradores y Choferes (Navegador)"]
        V["Portal Web Enviali - FastAPI + Jinja2 (Vercel Hobby *.vercel.app)"]
        T["Cloudflare Tunnel (HTTPS gratuito para demos)"]
        C -->|HTTPS| V
        V -->|HTTPS API| T
    end

    subgraph Docker["Infraestructura Distribuida Local (Docker Compose - red enviali-net)"]
        GW["API Gateway y Balanceador - Nginx (M4-M6)"]
        CEN["Nodo Central Enviali - FastAPI (Tarifas, Envíos, JWT, OTP)"]
        PG[("BD Central Maestra - PostgreSQL")]
        RED["Broker y Service Registry - Redis Pub/Sub (M3-M4)"]

        subgraph T1["Nodo Tienda 1 - Indumentaria"]
            E1["API Tienda 1 - FastAPI + Worker Pub/Sub"]
            DB1[("BD Local Tienda 1 - SQLite")]
            E1 --- DB1
        end

        subgraph T2["Nodo Tienda 2 - Alimentos"]
            E2["API Tienda 2 - FastAPI + Worker Pub/Sub"]
            DB2[("BD Local Tienda 2 - SQLite")]
            E2 --- DB2
        end

        T --> GW
        T -.->|Tracking directo ante caída de Central| E1
        T -.->|Tracking directo ante caída de Central| E2
        GW --> CEN
        CEN --- PG
        CEN -->|Publica eventos| RED
        E1 -->|REST síncrono: cotizar y crear| GW
        E2 -->|REST síncrono: cotizar y crear| GW
        RED -.->|Broadcast asíncrono| E1
        RED -.->|Broadcast asíncrono| E2
    end
```

---

## Entregas, Sprints y Tags

| Sprint | Módulo | Entregable | Tag Oficial | Lead / Reviewer | Estado |
|---|---|---|---|---|---|
| **Sprint 1** (Sem 1–2) | M1: Arquitectura | Entrega 0 (Plan del proyecto) y Entrega 1 (Modelo 4+1, sin código) | [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) / [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) | Lead: G. Gimenez · QA: M. Gomes | **Completado** |
| **Sprint 2** (Sem 3–4) | M2: Infraestructura | Entrega 2: Nodos separados en Docker Compose (`enviali-net`) + Portal en Vercel Hobby | [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura) | Lead: M. Gomes · QA: G. Gimenez | **Completado** |
| **Sprint 3** (Sem 5–7) | M3: Comunicación | Entrega 3: REST síncrono + Redis Pub/Sub + control optimista | [`v3-comunicacion`](https://github.com/MateoG-2004/enviali/releases/tag/v3-comunicacion) | Lead: G. Gimenez · QA: M. Gomes | **Completado** |
| **Sprint 4** (Sem 8–10) | M4: Middleware | Entrega 4: Contratos OpenAPI + API Gateway Nginx + Service Registry Redis TTL | `v4-middleware` | Lead: M. Gomes · QA: G. Gimenez | **En revisión** |
| **Sprint 5** (Sem 11–13) | M5: Seguridad | Entrega 5: JWT + OTP/PIN + HTTPS/TLS + Failover + Informe amenazas | `v5-seguridad` | Lead: G. Gimenez · QA: M. Gomes | Pendiente |
| **Sprint 6** (Sem 14–15) | M6: Escalabilidad | Entrega 6: Circuit Breaker + Retry/Caché + Escalado + Locust + Demo | `v6-final` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |

---

## Cómo Levantar el Entorno Localmente (Paso a Paso · Sprint 4)

> **Estado actual (Sprint 4 — Módulo 4 `v4-middleware`):** Sistema ejecutable bajo modelo **Distribuido → Microservicios** con **7 contenedores autónomos** (`postgres-central`, `redis`, `central`, `tienda-1`, `tienda-2`, `gateway`, `portal-web`) sobre la red bridge `enviali-net`.

### Prerrequisitos
- **Docker** y **Docker Compose** (plugin `docker compose`, probado en `Docker 29.1.3` / `29.9.2` + `Docker Compose 2.40.3` / `5.6.1`)
- **Cloudflare Tunnel (`cloudflared`)** *(opcional, solo si se desea exponer nodos locales con HTTPS hacia Vercel Hobby durante una demo pública)*

### 1. Clonar, configurar variables y levantar los 7 contenedores

```bash
# 1. Clonar el repositorio
git clone https://github.com/MateoG-2004/enviali.git
cd enviali

# 2. Copiar variables de entorno (sin secretos productivos)
cp .env.example .env
# Nota: si el puerto 8080 u 8090 está ocupado en tu equipo, ajustá PORTAL_PORT / GATEWAY_PORT en .env

# 3. Validar configuración, construir imágenes y levantar los nodos desde cero
docker compose config --quiet
docker compose down -v && docker compose up --build -d
docker compose ps
```

### 2. Verificar los endpoints, OpenAPI y Service Registry (`HTTP 200`)

| Servicio | Puerto local | Endpoints principales | Qué valida |
|---|---|---|---|
| **API Gateway (`gateway`)** | `8090` *(o `GATEWAY_PORT`)* | `/gateway/health`, `/docs`, `/openapi.json`, `/api/v1/registry`, `/tienda-1/*`, `/tienda-2/*` | Proxy inverso Nginx con resolución DNS dinámica y punto de entrada único |
| **Central (`central`)** | `8000` | `/health/live`, `/health/ready`, `/health`, `POST /api/v1/cotizar`, `POST /api/v1/envios`, `PATCH /api/v1/envios/{code}/estado`, `/api/v1/registry` | OpenAPI `0.4.0`, PostgreSQL (`tarifas_count: 3`), OCC (`409`), Pub/Sub y Service Registry |
| **Redis (`redis`)** | Interno `6379` | Healthcheck `redis-cli ping` | Broker Pub/Sub (`enviali:eventos:envios`) + Service Registry (`enviali:registry:*`, TTL `15s`) |
| **Tienda 1 (`tienda-1`)** | `8001` | `/health/live`, `/health/ready`, `/productos`, `POST /checkout`, `/ordenes`, `/replica/tracking/{code}` | SQLite aislado, discovery *client-side* (`redis_registry`), OpenAPI `0.4.0` y worker `redis.asyncio` |
| **Tienda 2 (`tienda-2`)** | `8002` | `/health/live`, `/health/ready`, `/productos`, `POST /checkout`, `/ordenes`, `/replica/tracking/{code}` | SQLite aislado (`alimentos`), filtrado por `tienda_id` |
| **Portal Web (`portal-web`)** | `8080` *(o `PORTAL_PORT`)* | `/`, `/partials/nodos`, `/partials/registry`, `/acciones/*`, `/partials/tracking`, `/health` | Monitor `3 / 3 UP` (`live + ready`), Service Registry Redis, links OpenAPI y flujo M3 |

```bash
curl -fsS http://localhost:8090/gateway/health
curl -fsS http://localhost:8090/openapi.json | head -c 200
curl -fsS http://localhost:8090/tienda-1/openapi.json | head -c 200
curl -fsS http://localhost:8090/api/v1/registry
curl -fsS http://localhost:8000/health/live && curl -fsS http://localhost:8000/health/ready
curl -fsS http://localhost:8001/health/live && curl -fsS http://localhost:8001/health/ready
```

### 3. Flujo M4 completo: Gateway, Discovery `redis_registry`, expiración TTL, `409` y autonomía

Desde `http://localhost:8080` *(o `PORTAL_PORT`)* y `http://localhost:8090/docs` podés inspeccionar contratos y probar el flujo completo:

```bash
# 1. Checkout vía API Gateway (Tienda 1 descubre a Central en Redis: discovery_source="redis_registry")
curl -fsS -X POST http://localhost:8090/tienda-1/checkout \
  -H "Content-Type: application/json" \
  -d '{"producto_sku":"IND-REM-001","cantidad":1,"zona_codigo":2,"comprador_email":"demo@enviali.test","direccion_destino":"Av. Colon 1200"}'

# 2. Desde :8080, usar "Disparar colisión concurrente" sobre el tracking_code obtenido (200 OK + 409 Conflict)
#    y confirmar réplica Pub/Sub vía Gateway + aislamiento entre tiendas:
curl -fsS http://localhost:8090/tienda-1/replica/tracking/<TRACKING_CODE>
curl -i -sS http://localhost:8090/tienda-2/replica/tracking/<TRACKING_CODE>   # HTTP 404

# 3. Probar deregistro y expiración automática por TTL (15s) en Redis Registry
docker compose kill -s SIGKILL tienda-2
# Esperar >15s tras la caída abrupta -> GET /api/v1/registry/tienda-2 pasa a HTTP 404 automáticamente
curl -i -sS http://localhost:8090/api/v1/registry/tienda-2
docker compose start tienda-2

# 4. Detener Central y confirmar que Gateway, Tienda 1 y Portal Web siguen operativos
docker compose stop central
curl -fsS http://localhost:8090/gateway/health
curl -fsS http://localhost:8090/tienda-1/replica/tracking/<TRACKING_CODE>
curl -fsS http://localhost:8080/partials/registry   # HTTP 200 (degradación limpia)
docker compose start central
```

### 4. Ejecutar pruebas automatizadas (`pytest`, `27 passed`) y apagar limpiamente

```bash
# Ejecutar todas las suites dentro de cada servicio (10 + 9 + 8 = 27 passed)
docker compose exec -T central python -m pytest -v
docker compose exec -T tienda-1 python -m pytest -v
docker compose exec -T portal-web python -m pytest -v

# Reproducir pruebas específicas de contratos/registry y colisión concurrente (409)
docker compose exec -T central python -m pytest -v tests/test_contratos_registry.py tests/test_concurrencia.py
docker compose exec -T tienda-1 python -m pytest -v tests/test_contratos_discovery.py

# Detener los contenedores conservando volúmenes locales (agregar -v para reiniciar BDs desde cero)
docker compose down
```

### 5. Portal público en Vercel Hobby y exposición opcional con `cloudflared`

- **Despliegue público del portal (\$0):** https://enviali.vercel.app configurado en **Vercel Hobby** con `Root Directory = portal_web` y `Application Preset = FastAPI`.
- **Demos públicas conectando nodos locales:** levantar los túneles gratuitos según el nodo o Gateway a exponer y configurar `GATEWAY_URL`, `CENTRAL_API_URL`, `TIENDA1_API_URL` y `TIENDA2_API_URL` en las variables de entorno de Vercel:
  ```bash
  cloudflared tunnel --url http://localhost:8090
  cloudflared tunnel --url http://localhost:8000
  cloudflared tunnel --url http://localhost:8001
  cloudflared tunnel --url http://localhost:8002
  ```

---

## Documentación y Entregables

- **Entrega 0 — Plan del Proyecto:** [`docs/entrega-0/`](docs/entrega-0/)
- **Entrega 1 — Propuesta de Arquitectura (4+1 de Kruchten):** [`docs/entrega-1/`](docs/entrega-1/)
  - **Infografía descriptiva y técnica:** [`docs/entrega-1/infografia-enviali.png`](docs/entrega-1/infografia-enviali.png)
- **Entrega 2 — Arquitectura de Infraestructura (Módulo 2):** [`docs/entrega-2/`](docs/entrega-2/)
  - **Informe técnico y evidencia reproducible M2:** [`docs/entrega-2/informe-infraestructura.md`](docs/entrega-2/informe-infraestructura.md)
- **Entrega 3 — Comunicación y Sincronización (Módulo 3):** [`docs/entrega-3/`](docs/entrega-3/)
  - **Informe de comunicación, concurrencia y evidencias M3:** [`docs/entrega-3/informe-comunicacion.md`](docs/entrega-3/informe-comunicacion.md)
- **Entrega 4 — Middleware y Descubrimiento de Servicios (Módulo 4):** [`docs/entrega-4/`](docs/entrega-4/)
  - **Informe de middleware, contratos OpenAPI y Service Registry M4:** [`docs/entrega-4/informe-middleware.md`](docs/entrega-4/informe-middleware.md)
  - **Contratos OpenAPI 3.1 exportados:** [`contracts/`](contracts/) (`central-openapi.json` y `ecommerce-openapi.json`)
- **Portal Web Público (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** [Kanban/Scrum Enviali](https://github.com/users/MateoG-2004/projects/1)

---

## Flujo de Trabajo en Git y GitHub

- **Rama principal:** `main` protegida (prohibido pushear directo; requiere Pull Request con al menos **1 aprobación cruzada**).
- **Ramas de trabajo:** `feature/m<modulo>-<descripcion>` vinculadas a su Issue correspondiente en **GitHub Projects**.
- **Documentación por entrega:** organizada bajo `docs/entrega-0/`, `docs/entrega-1/`, `docs/entrega-2/`, ..., `docs/entrega-6/` con un tag por hito certificado.

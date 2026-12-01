# Enviali — Plataforma Distribuida de Logística y Tracking de Envíos

Proyecto Final de **Programación Distribuida y Componentes** (Grupo N° 10 · Temática #9).

Enviali es una plataforma distribuida para centralizar la cotización de envíos (peso volumétrico vs. peso real y zonas geográficas) y el seguimiento de despachos para múltiples tiendas e-commerce, manteniendo la consulta de tracking operativa mediante réplicas locales SQLite + **Circuit Breaker** ante caídas del nodo central, **Proxy de Caché Redis**, validación de entregas con doble check + **OTP/PIN de 4 dígitos** y escalado horizontal detrás de **Nginx Gateway HTTPS/TLS**.

- **Portal Web Público (Vercel Hobby · \$0):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

---

## Integrantes y Roles

| Integrante | Legajo | Rol en Sprint 6 (M6 · `v6-final`) | Rotación Lead / Reviewer |
|---|---|---|---|
| **Mateo Agustin Gomes** | `177320` | Lead Developer (M6) | Lead en M2, M4 y M6 · Reviewer en M1, M3 y M5 |
| **Guillermo Gabriel Gimenez** | `179794` | Reviewer / QA (M6) + Diseñador UI (`portal_web/` M5–M6) | Lead en M1, M3 y M5 · Reviewer en M2, M4 y M6 |

---

## Propuesta de Arquitectura (100% Gratuita · Python-First)

Toda la solución utiliza herramientas gratuitas (**\$0**) y un stack unificado en **Python + FastAPI**:

- **Portal web público (`https://enviali.vercel.app`):** **FastAPI + Jinja2 + CSS propio (Light/Dark) + HTMX/JS mínimo** desplegado en **Vercel Hobby** (`Root Directory = portal_web`, HTTPS gratuito sin dominio pago). Integra segregación SSR por rol (`PUBLIC`, `TIENDA`, `CHOFER`, `ADMIN`), login JWT en cookie `HttpOnly`, cotizador volumétrico, checkout con PIN OTP, doble check, visor de Service Registry multi-réplica (`/partials/registry`), métricas de Caché Redis (`/partials/cache`), estado Circuit Breaker (`/partials/circuit-breaker`), failover/reconciliación (`/partials/failover`) y degradación limpia `HTTP 200` sin túnel.
- **Nodos distribuidos (Docker Compose — red `enviali-net`):**
  - **API Gateway y Balanceador (`gateway`):** **Nginx (`nginx:1.27-alpine`, `infra/nginx/`)** con **HTTPS/TLS 1.2+1.3** (`${GATEWAY_TLS_PORT:-8443}:443`) usando CA interna autogenerada (`enviali-ca.crt`), HSTS y redirección `301` desde `:8090` (preservando `/gateway/health`); resolución DNS dinámica (`127.0.0.11 valid=5s`), `proxy_next_upstream` y encabezado `X-Upstream-Addr` para balancear múltiples réplicas de `central` sin `depends_on` bloqueante.
  - **Nodo Central (`central`, escalable `--scale central=3`):** API FastAPI `0.6.0` (`services/central/`, contrato en `contracts/central-openapi.json`, `15` paths) + **PostgreSQL 16** (`postgres-central`, bootstrap serializado con `pg_advisory_lock`). Implementa JWT `HS256` (`PyJWT`) + `bcrypt`, RBAC multi-tenant, doble check en depósito, validación OTP/PIN con `hmac.compare_digest`, control optimista (`409`), **Proxy de Caché en Redis** (`GET /api/v1/resiliencia/cache` con invalidación explícita), sondas `/health/live` vs. `/health/ready` y Service Registry (`/api/v1/registry`).
  - **Broker, Service Registry y Caché (`redis`):** `redis:7-alpine` operando simultáneamente el canal Pub/Sub `enviali:eventos:envios`, el registro dinámico `enviali:registry:*` (heartbeat `5s`, TTL `15s`) y el Proxy de Caché compartido (`enviali:cache:*`).
  - **Nodos E-commerce (`tienda-1`, `tienda-2`):** Contenedores independientes (`services/ecommerce/`, contrato `0.6.0` en `contracts/ecommerce-openapi.json`, `12` paths) con **SQLite** aislado por volumen (`tienda1_data`, `tienda2_data`), validación TLS real con CA (`ssl.create_default_context`), cliente JWT automático (`_CentralTokenProvider`), discovery *client-side*, **Circuit Breaker (`pybreaker`) + Retry exponencial + fallback SQLite** (`GET /resiliencia/circuit-breaker`), worker `redis.asyncio`, lectura local `/replica/tracking/{code}`, `/failover/status` y reconciliación explícita (`POST /replica/reconciliar`).
- **Pruebas de carga (`loadtest/`):** suite reproducible con **Locust** (`loadtest/locustfile.py`) comparando `1` vs `3` instancias de `central` con validación TLS real sobre `enviali-ca.crt`.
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
        GW["API Gateway y Balanceador - Nginx TLS 1.2/1.3 (M4-M6)"]
        CEN["Nodo Central x1..x3 - FastAPI + Cache Redis (M2-M6)"]
        PG[("BD Central Maestra - PostgreSQL 16")]
        RED["Broker Pub/Sub, Service Registry y Caché - Redis 7"]

        subgraph T1["Nodo Tienda 1 - Indumentaria"]
            E1["API Tienda 1 - FastAPI + pybreaker + Worker Pub/Sub"]
            DB1[("BD Local Tienda 1 - SQLite")]
            E1 --- DB1
        end

        subgraph T2["Nodo Tienda 2 - Alimentos"]
            E2["API Tienda 2 - FastAPI + pybreaker + Worker Pub/Sub"]
            DB2[("BD Local Tienda 2 - SQLite")]
            E2 --- DB2
        end

        T --> GW
        T -.->|Tracking directo ante caída de Central| E1
        T -.->|Tracking directo ante caída de Central| E2
        GW -->|"Round-robin DNS (--scale central=3)"| CEN
        CEN --- PG
        CEN <-->|Caché, Registry y Pub/Sub| RED
        E1 -->|"Circuit Breaker + Retry -> HTTPS"| GW
        E2 -->|"Circuit Breaker + Retry -> HTTPS"| GW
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
| **Sprint 4** (Sem 8–10) | M4: Middleware | Entrega 4: Contratos OpenAPI + API Gateway Nginx + Service Registry Redis TTL | [`v4-middleware`](https://github.com/MateoG-2004/enviali/releases/tag/v4-middleware) | Lead: M. Gomes · QA: G. Gimenez | **Completado** |
| **Sprint 5** (Sem 11–13) | M5: Seguridad | Entrega 5: JWT + RBAC + OTP/PIN + HTTPS/TLS + Failover + Informe STRIDE + UI | [`v5-seguridad`](https://github.com/MateoG-2004/enviali/releases/tag/v5-seguridad) | Lead/UI: G. Gimenez · QA: M. Gomes | **Completado** |
| **Sprint 6** (Sem 14–15) | M6: Escalabilidad | Entrega 6: Circuit Breaker + Retry/Caché Redis + `--scale central=3` + Locust + UI | `v6-final` | Lead: M. Gomes · QA/UI: G. Gimenez | **En cierre** |

---

## Cómo Levantar el Entorno Localmente (Paso a Paso · Sprint 6)

> **Estado actual (Sprint 6 — Módulo 6 `v6-final`):** Sistema ejecutable bajo modelo **Distribuido → Microservicios** con **escalado horizontal real (`--scale central=3`)** detrás de **Nginx API Gateway HTTPS/TLS**.

### Prerrequisitos
- **Docker** y **Docker Compose** (plugin `docker compose`, probado en `Docker 29.9.2` + `Docker Compose 5.6.1`)
- **Cloudflare Tunnel (`cloudflared`)** *(opcional, solo si se desea exponer nodos locales con HTTPS hacia Vercel Hobby durante una demo pública)*

### 1. Clonar, configurar variables y levantar el cluster con 3 réplicas de Central

```bash
# 1. Clonar el repositorio
git clone https://github.com/MateoG-2004/enviali.git
cd enviali

# 2. Copiar variables de entorno (incluye CACHE_TTL_SECONDS=60, CB_FAIL_MAX=3, CB_RESET_TIMEOUT=15)
cp .env.example .env
# Nota: si el puerto 8080, 8090 u 8443 está ocupado en tu equipo, ajustá PORTAL_PORT / GATEWAY_PORT / GATEWAY_TLS_PORT

# 3. Validar configuración, construir imágenes y levantar los nodos con 3 réplicas de Central
docker compose config --quiet
docker compose down -v && docker compose up --build -d --scale central=3
docker compose ps
```

### 2. Verificar HTTPS/TLS, contratos OpenAPI `0.6.0`, Caché Redis y Circuit Breaker

| Servicio | Puerto local | Endpoints principales | Qué valida |
|---|---|---|---|
| **API Gateway (`gateway`)** | `8443` (HTTPS) · `8090` (`301`) | `/gateway/health`, `/docs`, `/openapi.json`, `/api/v1/*`, `/tienda-1/*`, `/tienda-2/*` | TLS 1.2/1.3 con CA interna (`enviali-ca.crt`), balanceo DNS `--scale central=3` y `X-Upstream-Addr` |
| **Central (`central` ×3)** | Interno `8000` (vía `:8443`) | `/health/live`, `/health/ready`, `/api/v1/auth/login`, `/api/v1/cotizar`, `/api/v1/envios/{code}`, `/api/v1/resiliencia/cache`, `/api/v1/registry` | JWT `HS256`, RBAC, OTP, Proxy de Caché Redis, invalidación y `pg_advisory_lock` |
| **Redis (`redis`)** | Interno `6379` | Healthcheck `redis-cli ping` | Broker Pub/Sub (`enviali:eventos:envios`), Service Registry (`enviali:registry:*`) y Caché (`enviali:cache:*`) |
| **Tienda 1 / 2 (`tienda-1`, `tienda-2`)** | `8001` / `8002` | `/checkout`, `/replica/tracking/{code}`, `/failover/status`, `/replica/reconciliar`, `/resiliencia/circuit-breaker` | SQLite aislado, TLS CA real, `pybreaker` + Retry exponencial y failover |
| **Portal Web (`portal-web`)** | `8080` *(o `PORTAL_PORT`)* | `/`, `/partials/registry`, `/partials/cache`, `/partials/circuit-breaker`, `/partials/failover`, `/health` | UI cálida Light/Dark, segregación SSR por rol y degradación `HTTP 200` |

```bash
# Extraer la CA pública del Gateway para verificar TLS sin desactivar validación
docker compose cp gateway:/certs-public/enviali-ca.crt /tmp/enviali-ca.crt
curl -sI http://localhost:8090/api/v1/registry                        # HTTP 301 -> https://...
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/gateway/health
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/api/v1/registry/central
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/api/v1/resiliencia/cache
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/tienda-1/resiliencia/circuit-breaker
```

### 3. Probar Circuit Breaker, Failover SQLite y Pruebas de Carga Locust

```bash
# Detener Central, provocar 3 fallos en tienda-1 para abrir el Circuit Breaker y consultar SQLite local
docker compose stop central
for i in 1 2 3; do
  curl --cacert /tmp/enviali-ca.crt -s -o /dev/null -w "intento $i -> HTTP %{http_code}\n" \
    -X POST https://localhost:8443/tienda-1/checkout \
    -H "Content-Type: application/json" \
    -d '{"producto_sku":"IND-REM-001","cantidad":1,"zona_codigo":1,"comprador_email":"demo@enviali.test","direccion_destino":"Av. Colon 1200"}'
done
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/tienda-1/resiliencia/circuit-breaker
docker compose start central

# Ejecutar prueba de carga Locust (ej. 40 usuarios durante 30s sobre https://gateway)
mkdir -p /tmp/locust-out && chmod 777 /tmp/locust-out
docker run --rm --network enviali-net \
  -v "$PWD/loadtest:/mnt/locust:ro" -v enviali_tls_ca_public:/certs:ro -v /tmp/locust-out:/out \
  -e REQUESTS_CA_BUNDLE=/certs/enviali-ca.crt \
  locustio/locust -f /mnt/locust/locustfile.py --headless -H https://gateway -u 40 -r 10 -t 30s --csv=/out/run_3
```

### 4. Ejecutar pruebas automatizadas (`pytest`, `55 passed`) y apagar limpiamente

```bash
# Ejecutar todas las suites dentro de cada servicio (16 + 18 + 21 = 55 passed)
docker compose exec -T --index=1 central python -m pytest -v
docker compose exec -T tienda-1 python -m pytest -v
docker compose exec -T portal-web python -m pytest -v

# Limpiar artefactos temporales y detener contenedores
rm -rf /tmp/locust-out /tmp/enviali-ca.crt
docker compose down -v
```

### 5. Portal público en Vercel Hobby y exposición opcional con `cloudflared`

- **Despliegue público del portal (\$0):** https://enviali.vercel.app configurado en **Vercel Hobby** con `Root Directory = portal_web` y `Application Preset = FastAPI`.
- **Demos públicas conectando nodos locales:** levantar los túneles gratuitos según los nodos o Gateway a exponer y configurar `GATEWAY_URL`, `CENTRAL_API_URL`, `TIENDA1_API_URL` y `TIENDA2_API_URL` en las variables de entorno de Vercel:
  ```bash
  cloudflared tunnel --url http://localhost:8090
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
  - **Contratos OpenAPI 3.1 exportados (`0.6.0`):** [`contracts/`](contracts/) (`central-openapi.json` y `ecommerce-openapi.json`)
- **Entrega 5 — Seguridad, Confidencialidad y Failover (Módulo 5):** [`docs/entrega-5/`](docs/entrega-5/)
  - **Informe de seguridad, análisis STRIDE y evidencia de recuperación ante fallos:** [`docs/entrega-5/informe-seguridad.md`](docs/entrega-5/informe-seguridad.md)
  - **Certificación QA Entrega 5 (`v5-seguridad`):** [`docs/entrega-5/certificacion-entrega-5.md`](docs/entrega-5/certificacion-entrega-5.md)
- **Entrega 6 — Patrones de Diseño y Escalabilidad (Módulo 6):** [`docs/entrega-6/`](docs/entrega-6/)
  - **Informe de patrones, escalado horizontal y pruebas de carga Locust M6:** [`docs/entrega-6/informe-escalabilidad.md`](docs/entrega-6/informe-escalabilidad.md)
  - **Suite reproducible Locust:** [`loadtest/locustfile.py`](loadtest/locustfile.py)
- **Portal Web Público (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** [Kanban/Scrum Enviali](https://github.com/users/MateoG-2004/projects/1)

---

## Flujo de Trabajo en Git y GitHub

- **Rama principal:** `main` protegida (prohibido pushear directo; requiere Pull Request con al menos **1 aprobación cruzada**).
- **Ramas de trabajo:** `feature/m<modulo>-<descripcion>` vinculadas a su Issue correspondiente en **GitHub Projects**.
- **Documentación por entrega:** organizada bajo `docs/entrega-0/` hasta `docs/entrega-6/` en formato Markdown con un tag por hito certificado.

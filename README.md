# Enviali — Plataforma Distribuida de Logística y Tracking de Envíos

Proyecto Final de **Programación Distribuida y Componentes** (Grupo N° 10 · Temática #9).

Enviali es una plataforma distribuida para centralizar la cotización de envíos (peso volumétrico vs. peso real y zonas geográficas) y el seguimiento de despachos para múltiples tiendas e-commerce, manteniendo la consulta de tracking operativa mediante réplicas locales ante caídas del nodo central y validando entregas con doble check en depósito y código OTP/PIN de 4 dígitos.

- **Portal Web Público (Vercel Hobby · \$0):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

---

## Integrantes y Roles

| Integrante | Legajo | Rol en Sprint 3 (M3) | Rotación Lead / Reviewer |
|---|---|---|---|
| **Mateo Agustin Gomes** | `177320` | Reviewer / QA (M3) | Lead en M2, M4 y M6 · Reviewer en M1, M3 y M5 |
| **Guillermo Gabriel Gimenez** | `179794` | Lead Developer (M3) | Lead en M1, M3 y M5 · Reviewer en M2, M4 y M6 |

---

## Propuesta de Arquitectura (100% Gratuita · Python-First)

Toda la solución utiliza herramientas gratuitas (**\$0**) y un stack unificado en **Python + FastAPI**:

- **Portal web público (`https://enviali.vercel.app`):** **FastAPI + Jinja2 + CSS por CDN + HTMX/JS mínimo** desplegado en **Vercel Hobby** (`Root Directory = portal_web`, HTTPS gratuito sin dominio `.com` pago). Además del monitor M2 (`/`, `/partials/nodos`, `/health`), en M3 incorpora checkout REST síncrono, avance de estado, prueba de colisión concurrente (`409 Conflict`) y comparativa en vivo entre Central y las réplicas SQLite de cada tienda.
- **Nodos distribuidos (Docker Compose — red `enviali-net`):**
  - **Nodo Central (`central`):** API FastAPI (`services/central/`) + **PostgreSQL 16** (`postgres-central`, volumen `postgres_central_data`). Expone cotización (`/api/v1/cotizar`), alta/consulta de envíos (`/api/v1/envios`), transiciones con control optimista (`/api/v1/envios/{tracking_code}/estado` → `409 Conflict`) y publicación en Redis Pub/Sub.
  - **Broker de mensajería (`redis`):** `redis:7-alpine` con canal `enviali:eventos:envios` para difusión asíncrona de estados hacia tiendas.
  - **Nodos E-commerce (`tienda-1`, `tienda-2`):** Contenedores independientes (`services/ecommerce/`, imagen `enviali-ecommerce:local`) con **SQLite** local aislado por volumen (`tienda1_data`, `tienda2_data`), checkout síncrono contra Central (`POST /checkout`), worker `redis.asyncio` idempotente y consulta local `/replica/tracking/{tracking_code}` sin `depends_on` respecto de `central`.
  - **Evolución incremental (M4–M6):** **Nginx** como API Gateway / TLS autofirmado / balanceador + Service Registry en Redis con TTL (M4–M6), **JWT + OTP/PIN** (M5) y **Circuit Breaker + Retry + Locust** (M6).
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
| **Sprint 3** (Sem 5–7) | M3: Comunicación | Entrega 3: REST síncrono + Redis Pub/Sub + control optimista | `v3-comunicacion` | Lead: G. Gimenez · QA: M. Gomes | **En revisión** |
| **Sprint 4** (Sem 8–10) | M4: Middleware | Entrega 4: Contratos OpenAPI + API Gateway + Service Registry | `v4-middleware` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |
| **Sprint 5** (Sem 11–13) | M5: Seguridad | Entrega 5: JWT + OTP/PIN + HTTPS/TLS + Failover + Informe amenazas | `v5-seguridad` | Lead: G. Gimenez · QA: M. Gomes | Pendiente |
| **Sprint 6** (Sem 14–15) | M6: Escalabilidad | Entrega 6: Circuit Breaker + Retry/Caché + Escalado + Locust + Demo | `v6-final` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |

---

## Cómo Levantar el Entorno Localmente (Paso a Paso · Sprint 3)

> **Estado actual (Sprint 3 — Módulo 3 `v3-comunicacion`):** Sistema ejecutable bajo modelo **Distribuido → Microservicios** con **6 contenedores autónomos** (`postgres-central`, `redis`, `central`, `tienda-1`, `tienda-2`, `portal-web`) sobre la red bridge `enviali-net`.

### Prerrequisitos
- **Docker** y **Docker Compose** (plugin `docker compose`, probado en `Docker 29.1.3` / `29.9.2` + `Docker Compose 2.40.3` / `5.6.1`)
- **Cloudflare Tunnel (`cloudflared`)** *(opcional, solo si se desea exponer nodos locales con HTTPS hacia Vercel Hobby durante una demo pública)*

### 1. Clonar, configurar variables y levantar los 6 contenedores

```bash
# 1. Clonar el repositorio
git clone https://github.com/MateoG-2004/enviali.git
cd enviali

# 2. Copiar variables de entorno (sin secretos productivos)
cp .env.example .env
# Nota: si el puerto 8080 está ocupado en tu equipo, definí PORTAL_PORT=8081 en .env

# 3. Validar configuración, construir imágenes y levantar los nodos desde cero
docker compose config --quiet
docker compose down -v && docker compose up --build -d
docker compose ps
```

### 2. Verificar los endpoints y servicios de cada nodo (`HTTP 200`)

| Servicio | Puerto local | Endpoints principales | Qué valida |
|---|---|---|---|
| **Central (`central`)** | `8000` | `/health`, `/info`, `POST /api/v1/cotizar`, `POST /api/v1/envios`, `PATCH /api/v1/envios/{code}/estado` | PostgreSQL (`tarifas_count: 3`), cálculo volumétrico/zonal, control optimista (`409`) y publicación Redis Pub/Sub |
| **Redis (`redis`)** | Interno `6379` | Healthcheck `redis-cli ping` | Broker Pub/Sub canal `enviali:eventos:envios` (`healthy`) |
| **Tienda 1 (`tienda-1`)** | `8001` | `/health`, `/productos`, `POST /checkout`, `/ordenes`, `/replica/tracking/{code}` | SQLite aislado (`/data/tienda.db`), checkout REST síncrono (`503` si cae Central) y worker `redis.asyncio` |
| **Tienda 2 (`tienda-2`)** | `8002` | `/health`, `/productos`, `POST /checkout`, `/ordenes`, `/replica/tracking/{code}` | SQLite aislado (`alimentos`), filtrado por `tienda_id` |
| **Portal Web (`portal-web`)** | `8080` *(o `PORTAL_PORT`)* | `/`, `/partials/nodos`, `/acciones/*`, `/partials/tracking`, `/health` | Monitor `3 / 3 UP` + checkout, colisión `409` en 1 clic y comparativa Central vs. SQLite |

```bash
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8001/health
curl -fsS http://localhost:8002/health
curl -fsS http://localhost:8080/health
```

### 3. Flujo M3 completo: Checkout síncrono, colisión `409`, Pub/Sub y resiliencia

Desde `http://localhost:8080` *(o el puerto definido en `PORTAL_PORT`)* podés ejecutar todo el flujo en interfaz web, o reproducirlo por CLI:

```bash
# 1. Checkout síncrono en Tienda 1 (cotiza y registra envío v=1 en Central + OrdenLocal y réplica en SQLite)
curl -fsS -X POST http://localhost:8001/checkout \
  -H "Content-Type: application/json" \
  -d '{"producto_sku":"IND-REM-001","cantidad":2,"zona_codigo":2,"comprador_email":"demo@enviali.test","direccion_destino":"Av. Colon 1200"}'

# 2. Desde el portal web, usar "Disparar colisión concurrente" sobre el tracking_code obtenido
#    (envía 2 PATCH simultáneos con version_esperada=1 -> 1 gana 200 OK y v=2; el otro recibe 409 Conflict)

# 3. Verificar sincronización asíncrona por Redis Pub/Sub en Tienda 1 y aislamiento en Tienda 2
curl -fsS http://localhost:8001/replica/tracking/<TRACKING_CODE>
curl -i -sS http://localhost:8002/replica/tracking/<TRACKING_CODE>   # HTTP 404

# 4. Detener Central y confirmar que Tienda 1 sigue respondiendo el tracking desde su réplica SQLite
docker compose stop central
curl -sS -m 3 http://localhost:8000/health || echo "Central detenido como se esperaba"
curl -fsS http://localhost:8001/replica/tracking/<TRACKING_CODE>
curl -fsS http://localhost:8002/health
docker compose start central
```

### 4. Ejecutar pruebas automatizadas (`pytest`, `18 passed`) y apagar limpiamente

```bash
# Ejecutar todas las suites dentro de cada servicio (7 + 5 + 6 = 18 passed)
docker compose exec -T central python -m pytest -v
docker compose exec -T tienda-1 python -m pytest -v
docker compose exec -T portal-web python -m pytest -v

# Reproducir específicamente la prueba de colisión concurrente (HTTP 409 Conflict)
docker compose exec -T central python -m pytest -v -s tests/test_concurrencia.py

# Detener los contenedores conservando volúmenes locales (agregar -v para reiniciar BDs desde cero)
docker compose down
```

### 5. Portal público en Vercel Hobby y exposición opcional con `cloudflared`

- **Despliegue público del portal (\$0):** https://enviali.vercel.app configurado en **Vercel Hobby** con `Root Directory = portal_web` y `Application Preset = FastAPI`.
- **Demos públicas conectando nodos locales:** levantar los túneles gratuitos según el nodo a exponer y configurar `CENTRAL_API_URL`, `TIENDA1_API_URL` y `TIENDA2_API_URL` en las variables de entorno de Vercel:
  ```bash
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
- **Portal Web Público (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** [Kanban/Scrum Enviali](https://github.com/users/MateoG-2004/projects/1)

---

## Flujo de Trabajo en Git y GitHub

- **Rama principal:** `main` protegida (prohibido pushear directo; requiere Pull Request con al menos **1 aprobación cruzada**).
- **Ramas de trabajo:** `feature/m<modulo>-<descripcion>` vinculadas a su Issue correspondiente en **GitHub Projects**.
- **Documentación por entrega:** organizada bajo `docs/entrega-0/`, `docs/entrega-1/`, `docs/entrega-2/`, ..., `docs/entrega-6/` con un tag por hito certificado.

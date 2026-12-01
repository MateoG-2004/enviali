# Enviali — Plataforma Distribuida de Logística y Tracking de Envíos

Proyecto Final de **Programación Distribuida y Componentes** (Grupo N° 10 · Temática #9).

Enviali es una plataforma distribuida para centralizar la cotización de envíos (peso volumétrico vs. peso real y zonas geográficas) y el seguimiento de despachos para múltiples tiendas e-commerce, manteniendo la consulta de tracking operativa mediante réplicas locales ante caídas del nodo central y validando entregas con doble check en depósito y código OTP/PIN de 4 dígitos.

- **Portal Web Público (Vercel Hobby · \$0):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

---

## Integrantes y Roles

| Integrante | Legajo | Rol en Sprint 5 (M5) | Rotación Lead / Reviewer |
|---|---|---|---|
| **Guillermo Gabriel Gimenez** | `179794` | Lead Developer (M5) + Diseñador UI (`portal_web/` M5–M6) | Lead en M1, M3 y M5 · Reviewer en M2, M4 y M6 |
| **Mateo Agustin Gomes** | `177320` | Reviewer / QA (M5) | Lead en M2, M4 y M6 · Reviewer en M1, M3 y M5 |

---

## Propuesta de Arquitectura (100% Gratuita · Python-First)

Toda la solución utiliza herramientas gratuitas (**\$0**) y un stack unificado en **Python + FastAPI**:

- **Portal web público (`https://enviali.vercel.app`):** **FastAPI + Jinja2 + CSS propio (Light/Dark) + HTMX/JS mínimo** desplegado en **Vercel Hobby** (`Root Directory = portal_web`, HTTPS gratuito sin dominio `.com` pago). Integra segregación SSR por rol (`PUBLIC`, `TIENDA`, `CHOFER`, `ADMIN`), login JWT en cookie `HttpOnly`, cotizador volumétrico, checkout con PIN OTP, doble check, visor de Service Registry (`/partials/registry`), estado de failover/reconciliación (`/partials/failover`) y degradación limpia `HTTP 200` sin túnel.
- **Nodos distribuidos (Docker Compose — red `enviali-net`):**
  - **API Gateway (`gateway`):** **Nginx (`nginx:1.27-alpine`, `infra/nginx/`)** con **HTTPS/TLS 1.2+1.3** (`${GATEWAY_TLS_PORT:-8443}:443`) usando CA interna autogenerada (`enviali-ca.crt`), HSTS y redirección `301` desde `:8090` (preservando `/gateway/health`); resolución DNS dinámica (`127.0.0.11`) sin `depends_on` bloqueante hacia `central` ni `redis`.
  - **Nodo Central (`central`):** API FastAPI `0.5.0` (`services/central/`, contrato formal en `contracts/central-openapi.json`, `14` paths) + **PostgreSQL 16** (`postgres-central`, tablas `usuarios` con `bcrypt`, `tarifas_zona`, `envios` con `otp_hash` y `version`, `historial_estados`). Implementa JWT `HS256`, RBAC multi-tenant, doble check en depósito, validación OTP/PIN de 4 dígitos con `hmac.compare_digest`, control optimista (`409`), sondas `/health/live` vs. `/health/ready`, autorregistro en Redis y discovery (`/api/v1/registry`).
  - **Broker y Service Registry (`redis`):** `redis:7-alpine` operando simultáneamente el canal Pub/Sub `enviali:eventos:envios` y el registro dinámico `enviali:registry:*` (heartbeat `5s`, expiración TTL `15s`).
  - **Nodos E-commerce (`tienda-1`, `tienda-2`):** Contenedores independientes (`services/ecommerce/`, contrato `0.5.0` en `contracts/ecommerce-openapi.json`, `11` paths) con **SQLite** aislado por volumen (`tienda1_data`, `tienda2_data`), validación TLS real con CA (`ssl.create_default_context`), cliente JWT automático (`_CentralTokenProvider`), discovery *client-side*, worker `redis.asyncio`, lectura local `/replica/tracking/{code}`, `/failover/status` y reconciliación explícita (`POST /replica/reconciliar`).
  - **Evolución incremental (M6):** **Circuit Breaker (`pybreaker`) + Retry/Caché Redis + escalado `--scale central=3` + Locust**.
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
| **Sprint 4** (Sem 8–10) | M4: Middleware | Entrega 4: Contratos OpenAPI + API Gateway Nginx + Service Registry Redis TTL | [`v4-middleware`](https://github.com/MateoG-2004/enviali/releases/tag/v4-middleware) | Lead: M. Gomes · QA: G. Gimenez | **Completado** |
| **Sprint 5** (Sem 11–13) | M5: Seguridad | Entrega 5: JWT + RBAC + OTP/PIN + HTTPS/TLS + Failover + Informe STRIDE + UI | `v5-seguridad` | Lead/UI: G. Gimenez · QA: M. Gomes | **En revisión** |
| **Sprint 6** (Sem 14–15) | M6: Escalabilidad | Entrega 6: Circuit Breaker + Retry/Caché + Escalado + Locust + Demo | `v6-final` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |

---

## Cómo Levantar el Entorno Localmente (Paso a Paso · Sprint 5)

> **Estado actual (Sprint 5 — Módulo 5 `v5-seguridad`):** Sistema ejecutable bajo modelo **Distribuido → Microservicios** con **7 contenedores autónomos** (`postgres-central`, `redis`, `central`, `tienda-1`, `tienda-2`, `gateway` con HTTPS/TLS, `portal-web`) sobre la red bridge `enviali-net`.

### Prerrequisitos
- **Docker** y **Docker Compose** (plugin `docker compose`, probado en `Docker 29.9.2` + `Docker Compose 5.6.1`)
- **Cloudflare Tunnel (`cloudflared`)** *(opcional, solo si se desea exponer nodos locales con HTTPS hacia Vercel Hobby durante una demo pública)*

### 1. Clonar, configurar variables y levantar los 7 contenedores

```bash
# 1. Clonar el repositorio
git clone https://github.com/MateoG-2004/enviali.git
cd enviali

# 2. Copiar variables de entorno (incluye GATEWAY_TLS_PORT=8443 y credenciales dev seed)
cp .env.example .env
# Nota: si el puerto 8080, 8090 u 8443 está ocupado en tu equipo, ajustá PORTAL_PORT / GATEWAY_PORT / GATEWAY_TLS_PORT

# 3. Validar configuración, construir imágenes y levantar los nodos desde cero
docker compose config --quiet
docker compose down -v && docker compose up --build -d
docker compose ps
```

### 2. Verificar HTTPS/TLS, contratos OpenAPI `0.5.0` y Service Registry

| Servicio | Puerto local | Endpoints principales | Qué valida |
|---|---|---|---|
| **API Gateway (`gateway`)** | `8443` (HTTPS) · `8090` (`301`) | `/gateway/health`, `/docs`, `/openapi.json`, `/api/v1/*`, `/tienda-1/*`, `/tienda-2/*` | TLS 1.2/1.3 con CA interna (`enviali-ca.crt`), HSTS y redirección `301` desde HTTP |
| **Central (`central`)** | `8000` | `/health/live`, `/health/ready`, `/api/v1/auth/login`, `/api/v1/auth/me`, `/api/v1/auth/usuarios`, `/api/v1/envios/{code}/entregar` | JWT `HS256` + `bcrypt`, RBAC multi-tenant, doble check, OTP 4 dígitos y PostgreSQL |
| **Redis (`redis`)** | Interno `6379` | Healthcheck `redis-cli ping` | Broker Pub/Sub (`enviali:eventos:envios`) + Service Registry (`enviali:registry:*`, TTL `15s`) |
| **Tienda 1 / 2 (`tienda-1`, `tienda-2`)** | `8001` / `8002` | `/health/live`, `/health/ready`, `/checkout`, `/replica/tracking/{code}`, `/failover/status`, `/replica/reconciliar` | SQLite aislado, TLS CA real, cliente JWT automático y failover + reconciliación |
| **Portal Web (`portal-web`)** | `8080` *(o `PORTAL_PORT`)* | `/`, `/acciones/login`, `/acciones/entregar`, `/partials/failover`, `/acciones/reconciliar`, `/partials/registry`, `/health` | UI cálida Light/Dark, segregación SSR por rol, cookie `HttpOnly` y degradación `HTTP 200` |

```bash
# Extraer la CA pública del Gateway para verificar TLS sin desactivar validación
docker compose cp gateway:/certs-public/enviali-ca.crt /tmp/enviali-ca.crt
curl -sI http://localhost:8090/api/v1/registry                        # HTTP 301 -> https://...
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/gateway/health
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/api/v1/registry
openssl s_client -connect localhost:8443 -tls1_1 </dev/null          # rechazado (solo TLS 1.2/1.3)
```

### 3. Flujo M5 completo: JWT/RBAC, doble check, OTP/PIN y failover sin SPOF

- **Cuentas dev seed configuradas en `.env.example`:** `admin@enviali.local` (`admin123`), `tienda1@enviali.local` (`tienda123`), `tienda2@enviali.local` (`tienda234`) y `chofer@enviali.local` (`chofer123`).
- Desde `http://localhost:8080` *(o `PORTAL_PORT`)* o vía Gateway `https://localhost:8443`:

```bash
# 1. Autenticarse como TIENDA y CHOFER
TOKEN_TIENDA=$(curl --cacert /tmp/enviali-ca.crt -fsS -X POST https://localhost:8443/api/v1/auth/login \
  -H "Content-Type: application/json" -d '{"email":"tienda1@enviali.local","password":"tienda123"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
TOKEN_CHOFER=$(curl --cacert /tmp/enviali-ca.crt -fsS -X POST https://localhost:8443/api/v1/auth/login \
  -H "Content-Type: application/json" -d '{"email":"chofer@enviali.local","password":"chofer123"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 2. Checkout vía Gateway (devuelve tracking_code y otp_pin de 4 dígitos)
curl --cacert /tmp/enviali-ca.crt -fsS -X POST https://localhost:8443/tienda-1/checkout \
  -H "Content-Type: application/json" \
  -d '{"producto_sku":"IND-REM-001","cantidad":1,"zona_codigo":2,"comprador_email":"demo@enviali.test","direccion_destino":"Av. Colon 1200"}'

# 3. Probar RBAC + doble check + OTP (CREADO -> DESPACHADO_TIENDA -> EN_TRANSITO -> ENTREGADO)
#    y simular caída abrupta de Central para validar failover SQLite y reconciliación:
docker compose stop central
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/tienda-1/failover/status
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/tienda-1/replica/tracking/<TRACKING_CODE>
docker compose start central
curl --cacert /tmp/enviali-ca.crt -fsS -X POST https://localhost:8443/tienda-1/replica/reconciliar
```

### 4. Ejecutar pruebas automatizadas (`pytest`, `44 passed`) y apagar limpiamente

```bash
# Ejecutar todas las suites dentro de cada servicio (13 + 14 + 17 = 44 passed)
docker compose exec -T central python -m pytest -v
docker compose exec -T tienda-1 python -m pytest -v
docker compose exec -T portal-web python -m pytest -v

# Reproducir pruebas específicas de seguridad, autenticación y failover
docker compose exec -T central python -m pytest -v tests/test_seguridad.py
docker compose exec -T tienda-1 python -m pytest -v tests/test_auth_failover.py

# Limpiar certificado temporal y detener contenedores
rm -f /tmp/enviali-ca.crt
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
  - **Contratos OpenAPI 3.1 exportados (`0.5.0`):** [`contracts/`](contracts/) (`central-openapi.json` y `ecommerce-openapi.json`)
- **Entrega 5 — Seguridad, Confidencialidad y Failover (Módulo 5):** [`docs/entrega-5/`](docs/entrega-5/)
  - **Informe de seguridad, análisis STRIDE y evidencia de recuperación ante fallos:** [`docs/entrega-5/informe-seguridad.md`](docs/entrega-5/informe-seguridad.md)
- **Portal Web Público (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** [Kanban/Scrum Enviali](https://github.com/users/MateoG-2004/projects/1)

---

## Flujo de Trabajo en Git y GitHub

- **Rama principal:** `main` protegida (prohibido pushear directo; requiere Pull Request con al menos **1 aprobación cruzada**).
- **Ramas de trabajo:** `feature/m<modulo>-<descripcion>` vinculadas a su Issue correspondiente en **GitHub Projects**.
- **Documentación por entrega:** organizada bajo `docs/entrega-0/`, `docs/entrega-1/`, `docs/entrega-2/`, ..., `docs/entrega-6/` con un tag por hito certificado.

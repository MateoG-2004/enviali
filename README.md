# Enviali — Plataforma Distribuida de Logística y Tracking de Envíos

Proyecto Final de **Programación Distribuida y Componentes** (Grupo N° 10 · Temática #9).

Enviali es una plataforma distribuida para centralizar la cotización de envíos (peso volumétrico vs. peso real y zonas geográficas) y el seguimiento de despachos para múltiples tiendas e-commerce, manteniendo la consulta de tracking operativa mediante réplicas locales ante caídas del nodo central y validando entregas con doble check en depósito y código OTP/PIN de 4 dígitos.

- **Portal Web Público (Vercel Hobby · \$0):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

---

## Integrantes y Roles

| Integrante | Legajo | Rol en Sprint 2 (M2) | Rotación Lead / Reviewer |
|---|---|---|---|
| **Mateo Agustin Gomes** | `177320` | Lead Developer (M2) | Lead en M2, M4 y M6 · Reviewer en M1, M3 y M5 |
| **Guillermo Gabriel Gimenez** | `179794` | Reviewer / QA (M2) | Lead en M1, M3 y M5 · Reviewer en M2, M4 y M6 |

---

## Propuesta de Arquitectura (100% Gratuita · Python-First)

Toda la solución utiliza herramientas gratuitas (**\$0**) y un stack unificado en **Python + FastAPI**:

- **Portal web público (`https://enviali.vercel.app`):** **FastAPI + Jinja2 + CSS por CDN + HTMX/JS mínimo** desplegado en **Vercel Hobby** (`Root Directory = portal_web`, HTTPS gratuito sin dominio `.com` pago). En M2 monitorea el estado en paralelo de los nodos distribuidos (`/`, `/partials/nodos`, `/health`); en M3–M6 orquestará cotización/despacho/chofer hacia Central y tracking hacia las réplicas locales de cada tienda.
- **Nodos distribuidos (Docker Compose — red `enviali-net`):**
  - **Nodo Central (`central`):** API FastAPI (`services/central/`) + **PostgreSQL 16** (`postgres-central`, volumen `postgres_central_data`). En M2 expone `/health` y `/info` sobre `tarifas_zona`.
  - **Nodos E-commerce (`tienda-1`, `tienda-2`):** Contenedores independientes (`services/ecommerce/`, imagen `enviali-ecommerce:local`) con **SQLite** local aislado por volumen (`tienda1_data`, `tienda2_data`) y sin dependencia (`depends_on`) respecto de `central`.
  - **Evolución incremental (M3–M6):** **Redis** (`Pub/Sub` + caché + registro con TTL, desde M3/M4), **Nginx** como API Gateway / TLS autofirmado / balanceador (desde M4/M5/M6) y **Circuit Breaker + Retry + Locust** (M6).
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
| **Sprint 2** (Sem 3–4) | M2: Infraestructura | Entrega 2: Nodos separados en Docker Compose (`enviali-net`) + Portal en Vercel Hobby | `v2-infraestructura` | Lead: M. Gomes · QA: G. Gimenez | **En revisión** |
| **Sprint 3** (Sem 5–7) | M3: Comunicación | Entrega 3: REST síncrono + Redis Pub/Sub + control optimista | `v3-comunicacion` | Lead: G. Gimenez · QA: M. Gomes | Pendiente |
| **Sprint 4** (Sem 8–10) | M4: Middleware | Entrega 4: Contratos OpenAPI + API Gateway + Service Registry | `v4-middleware` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |
| **Sprint 5** (Sem 11–13) | M5: Seguridad | Entrega 5: JWT + OTP/PIN + HTTPS/TLS + Failover + Informe amenazas | `v5-seguridad` | Lead: G. Gimenez · QA: M. Gomes | Pendiente |
| **Sprint 6** (Sem 14–15) | M6: Escalabilidad | Entrega 6: Circuit Breaker + Retry/Caché + Escalado + Locust + Demo | `v6-final` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |

---

## Cómo Levantar el Entorno Localmente (Paso a Paso · Sprint 2)

> **Estado actual (Sprint 2 — Módulo 2 `v2-infraestructura`):** Sistema ejecutable bajo modelo **Distribuido → Microservicios** con **5 contenedores autónomos** (`postgres-central`, `central`, `tienda-1`, `tienda-2`, `portal-web`) sobre la red bridge `enviali-net`.

### Prerrequisitos
- **Docker** y **Docker Compose** (plugin `docker compose`, probado en `Docker 29.9.2` + `Docker Compose 5.6.1`)
- **Cloudflare Tunnel (`cloudflared`)** *(opcional, solo si se desea exponer nodos locales con HTTPS hacia Vercel Hobby durante una demo pública)*

### 1. Clonar, configurar variables y levantar los 5 contenedores

```bash
# 1. Clonar el repositorio
git clone https://github.com/MateoG-2004/enviali.git
cd enviali

# 2. Copiar variables de entorno (sin secretos productivos)
cp .env.example .env
# Nota: si el puerto 8080 está ocupado en tu equipo, definí PORTAL_PORT=8081 en .env

# 3. Validar configuración, construir imágenes y levantar los nodos en segundo plano
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

### 2. Verificar los endpoints de cada nodo (`HTTP 200`)

| Servicio | Puerto local | Endpoints | Qué valida |
|---|---|---|---|
| **Central (`central`)** | `8000` | `http://localhost:8000/health` y `/info` | Conexión real a PostgreSQL (`tarifas_count: 3`), `hostname` único |
| **Tienda 1 (`tienda-1`)** | `8001` | `http://localhost:8001/health` y `/info` | SQLite aislado (`/data/tienda.db`, `rubro: "indumentaria"`, `productos_count: 2`) |
| **Tienda 2 (`tienda-2`)** | `8002` | `http://localhost:8002/health` y `/info` | SQLite aislado (`/data/tienda.db`, `rubro: "alimentos"`, `productos_count: 2`) |
| **Portal Web (`portal-web`)** | `8080` *(o `PORTAL_PORT`)* | `http://localhost:8080/`, `/partials/nodos` y `/health` | Vista SSR + HTMX mostrando `Nodos operativos: 3 / 3` en estado `UP` |

```bash
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8001/health
curl -fsS http://localhost:8002/health
curl -fsS http://localhost:8080/health
```

### 3. Prueba física de autonomía e independencia entre nodos

```bash
# Detener únicamente el Nodo Central
docker compose stop central

# Confirmar que Central cae, pero Tienda 1, Tienda 2 y Portal Web siguen respondiendo 200 OK (2 / 3 nodos UP)
curl -sS -m 3 http://localhost:8000/health || echo "Central detenido como se esperaba"
curl -fsS http://localhost:8001/health
curl -fsS http://localhost:8002/health
curl -fsS -o /dev/null -w "Portal GET /: HTTP %{http_code}\n" http://localhost:8080/

# Recuperar el Nodo Central y confirmar vuelta a 3 / 3
docker compose start central
```

### 4. Ejecutar pruebas automatizadas (`pytest`) y apagar limpiamente

```bash
# Ejecutar tests unitarios e integración dentro de cada servicio (9 passed en total)
docker compose exec -T central python -m pytest -v
docker compose exec -T tienda-1 python -m pytest -v
docker compose exec -T portal-web python -m pytest -v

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
- **Portal Web Público (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** [Kanban/Scrum Enviali](https://github.com/users/MateoG-2004/projects/1)

---

## Flujo de Trabajo en Git y GitHub

- **Rama principal:** `main` protegida (prohibido pushear directo; requiere Pull Request con al menos **1 aprobación cruzada**).
- **Ramas de trabajo:** `feature/m<modulo>-<descripcion>` vinculadas a su Issue correspondiente en **GitHub Projects**.
- **Documentación por entrega:** organizada bajo `docs/entrega-0/`, `docs/entrega-1/`, `docs/entrega-2/`, ..., `docs/entrega-6/` con un tag por hito certificado.

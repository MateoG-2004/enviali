# Enviali — Plataforma Distribuida de Logística y Tracking de Envíos

Proyecto Final de **Programación Distribuida y Componentes** (Grupo N° 10).

Enviali es una plataforma distribuida para centralizar la cotización de envíos (peso volumétrico vs. peso real y zonas geográficas) y el seguimiento de despachos para múltiples tiendas e-commerce, manteniendo la consulta de tracking operativa mediante réplicas locales ante caídas del nodo central y validando entregas con doble check en depósito y código OTP/PIN de 4 dígitos.

---

## Integrantes y Roles

| Integrante | Legajo | Rol en Sprint 1 (M1) | Rotación Lead / Reviewer |
|---|---|---|---|
| **Guillermo Gabriel Gimenez** | `179794` | Lead Developer (M1) | Lead en M1, M3 y M5 · Reviewer en M2, M4 y M6 |
| **Mateo Agustin Gomes** | `177320` | Reviewer / QA (M1) & Repo Setup | Lead en M2, M4 y M6 · Reviewer en M1, M3 y M5 |

---

## Propuesta de Arquitectura (100% Gratuita · Python-First)

Toda la solución utiliza herramientas gratuitas (**\$0**) y un stack unificado en **Python + FastAPI**:

- **Portal web público (`*.vercel.app`):** **FastAPI + Jinja2 + CSS por CDN + HTMX/JS mínimo** desplegado en **Vercel Hobby** (HTTPS gratuito, sin dominio `.com` pago). Enruta cotización/despacho/chofer hacia el Nodo Central y consulta de tracking directamente hacia las réplicas locales de cada tienda.
- **Nodos distribuidos (Docker Compose — red `enviali-net`):**
  - **Nodo Central (`central`):** API FastAPI (motor tarifario por peso volumétrico `(L × A × H) / 5000` y zonas, trazabilidad, JWT, OTP/PIN) + **PostgreSQL**.
  - **Nodos E-commerce (`tienda-1`, `tienda-2`):** Contenedores independientes FastAPI con **SQLite** local aislado para catálogo, checkout y réplica de tracking.
  - **Mensajería y Descubrimiento:** **Redis** (`Pub/Sub` para sincronización asíncrona de estados y registro de nodos con TTL).
  - **Gateway / Balanceo / TLS:** **Nginx** como API Gateway, terminación TLS (certificados autofirmados en entorno local) y balanceador en pruebas de escalado horizontal.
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
        GW["API Gateway y Balanceador - Nginx"]
        CEN["Nodo Central Enviali - FastAPI (Tarifas, Envíos, JWT, OTP)"]
        PG[("BD Central Maestra - PostgreSQL")]
        RED["Broker y Service Registry - Redis (Pub/Sub)"]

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
| **Sprint 1** (Sem 1–2) | M1: Arquitectura | Entrega 0 (Plan del proyecto) y Entrega 1 (Modelo 4+1, sin código) | `v0-plan-proyecto` / `v1-arquitectura` | Lead: G. Gimenez · QA: M. Gomes | En curso |
| **Sprint 2** (Sem 3–4) | M2: Infraestructura | Entrega 2: Nodos separados en Docker Compose (`enviali-net`) | `v2-infraestructura` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |
| **Sprint 3** (Sem 5–7) | M3: Comunicación | Entrega 3: REST síncrono + Redis Pub/Sub + control optimista | `v3-comunicacion` | Lead: G. Gimenez · QA: M. Gomes | Pendiente |
| **Sprint 4** (Sem 8–10) | M4: Middleware | Entrega 4: Contratos OpenAPI + API Gateway + Service Registry | `v4-middleware` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |
| **Sprint 5** (Sem 11–13) | M5: Seguridad | Entrega 5: JWT + OTP/PIN + HTTPS/TLS + Failover + Informe amenazas | `v5-seguridad` | Lead: G. Gimenez · QA: M. Gomes | Pendiente |
| **Sprint 6** (Sem 14–15) | M6: Escalabilidad | Entrega 6: Circuit Breaker + Retry/Caché + Escalado + Locust + Demo | `v6-final` | Lead: M. Gomes · QA: G. Gimenez | Pendiente |

---

## Cómo Levantar el Entorno Localmente

> **Estado actual (Sprint 1 — Entrega 0 / Entrega 1):** Por requisito de la cátedra, la etapa de Propuesta de Arquitectura **no incluye código de aplicación** todavía. La implementación ejecutable comienza en **Sprint 2 (`v2-infraestructura`)**.

### Prerrequisitos
- **Python 3.12+**
- **Docker** y **Docker Compose** (plugin `docker compose`)
- **Cloudflare Tunnel (`cloudflared`)** y cuenta gratuita en **Vercel Hobby** (para exposición pública sin dominio pago)

### Flujo de ejecución previsto (a partir de Sprint 2)
```bash
# 1. Clonar el repositorio
git clone https://github.com/MateoG-2004/enviali.git
cd enviali

# 2. Levantar los nodos distribuidos aislados (disponible desde v2-infraestructura)
docker compose up --build

# 3. (Opcional para demos públicas) Exponer los nodos locales hacia el portal en Vercel
cloudflared tunnel --url http://localhost:8000
```

---

## Documentación y Entregables

- **Entrega 0 — Plan del Proyecto:** [`docs/entrega-0/`](docs/entrega-0/)
- **Entrega 1 — Propuesta de Arquitectura (4+1 de Kruchten):** [`docs/entrega-1/`](docs/entrega-1/)
  - **Infografía descriptiva y técnica:** [`docs/entrega-1/infografia-enviali.png`](docs/entrega-1/infografia-enviali.png)
- **Tablero Scrum (GitHub Projects):** [Kanban/Scrum Enviali](https://github.com/users/MateoG-2004/projects/1)

---

## Flujo de Trabajo en Git y GitHub

- **Rama principal:** `main` protegida (prohibido pushear directo; requiere Pull Request con al menos **1 aprobación cruzada**).
- **Ramas de trabajo:** `feature/m<modulo>-<descripcion>` vinculadas a su Issue correspondiente en **GitHub Projects**.
- **Documentación por entrega:** organizada bajo `docs/entrega-0/`, `docs/entrega-1/`, ..., `docs/entrega-6/` con un tag por hito certificado.

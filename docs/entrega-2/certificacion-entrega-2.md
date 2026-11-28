# Certificación de Entrega — Entrega 2: Infraestructura

**Módulo 2 — Arquitectura de infraestructura (Vista Física)**  
*Esqueleto real ejecutable con nodos físicamente separados en Docker Compose, operación autónoma verificada y justificación formal del modelo de ejecución.*

---

## Datos generales

| Campo | Valor |
|---|---|
| **Grupo N°** | 10 |
| **Integrantes** | Mateo Agustin Gomes (`@MateoG-2004`, Leg. `177320` — Lead M2) · Guillermo Gabriel Gimenez (`@gabexe`, Leg. `179794` — Reviewer / QA M2) |
| **Temática** | Logística y tracking de envíos (Temática #9) — *Enviali S.R.L.* |
| **Dominio / Repositorio** | https://github.com/MateoG-2004/enviali (Portal público gratuito: https://enviali.vercel.app) |
| **Área / Sector empresarial** | Movilidad y logística · E-commerce y última milla |
| **Tag / Release de esta entrega** | `v2-infraestructura` |
| **Fecha de entrega** | 28/11/2026 |

---

## Checklist de la entrega (Auditoría QA en segunda máquina — Guillermo Gimenez)

| Requisito de la entrega | Cumple | Justificación breve / evidencia |
|---|---|---|
| Hay al menos dos nodos separados funcionando (contenedores o procesos distintos). | [x] Sí | Cinco contenedores autónomos orquestados en [`docker-compose.yml`](https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml) sobre `enviali-net`: `postgres-central` (`postgres:16-alpine`), `central` (`hostname: 5d5cadf332ba`), `tienda-1` (`hostname: 03b4f8336e51`), `tienda-2` (`hostname: 91d18b756e39`) y `portal-web` (`hostname: 1767044e974b`), más despliegue en **Vercel Hobby** (`https://enviali.vercel.app`, `hostname: 169.254.42.147`). |
| La separación es real: cada nodo puede iniciarse/detenerse de forma independiente. | [x] Sí | `tienda-1`, `tienda-2` y `portal-web` no declaran `depends_on` hacia `central` ni hacia `postgres-central`. Validado físicamente con `docker compose stop central`: `:8000/health` rechazó conexión mientras `:8001/health`, `:8002/health` y `:8080/` mantuvieron `HTTP 200` (`Nodos operativos: 2 / 3`), recuperando `3 / 3` tras `docker compose start central`. |
| Se identificó el modelo de ejecución elegido (cliente-servidor / P2P / microservicios). | [x] Sí | Clasificado formalmente en [`informe-infraestructura.md`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-2/informe-infraestructura.md) bajo **Arquitectura Distribuida → Modelo de ejecución: Microservicios** (contrastado frente a Centralizado/Paralelo y Cliente-Servidor/P2P) y expuesto por API en `GET /info` (`"execution_model": "microservicios"`). |
| El modelo de ejecución elegido está justificado en función del caso de uso. | [x] Sí | Aislamiento de dominios de falla y persistencia heterogénea por servicio (**PostgreSQL 16** en `central` con 3 tarifas vs. **SQLite** aislado por volumen en `tienda-1` y `tienda-2` con 2 SKUs cada uno) y alcance incremental explícito hacia M3–M6 documentado en [`informe-infraestructura.md`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-2/informe-infraestructura.md). |
| El `README.md` explica cómo levantar el entorno localmente (paso a paso). | [x] Sí | Guía paso a paso probada en [`README.md`](https://github.com/MateoG-2004/enviali/blob/main/README.md): configuración `.env`, `docker compose up --build -d`, endpoints `8000`–`8002` y `8080`, prueba `docker compose stop central`, `python -m pytest -v`, deploy en **Vercel Hobby** (`Root Directory = portal_web`) y túnel opcional `cloudflared`. |

---

## Verificaciones adicionales de QA (Sprint 2 — Reproducibilidad desde cero)

- [x] **Reproducibilidad limpia en segunda máquina (`28/11/2026` · Docker `29.9.2` / Docker Compose `5.6.1`):** ejecución de `git pull origin main` (`6b91bb9`) + `docker compose down -v && docker compose up --build -d` creando desde cero los volúmenes `postgres_central_data`, `tienda1_data` y `tienda2_data`, con seed idempotente verificado (`tarifas_count: 3`, `productos_count: 2` por tienda).
- [x] **Suites de pruebas automatizadas (`9 passed`):**
  - `docker compose exec -T central python -m pytest -v` → `3 passed` (`1.50s`)
  - `docker compose exec -T tienda-1 python -m pytest -v` → `3 passed` (`1.35s`)
  - `docker compose exec -T portal-web python -m pytest -v` → `3 passed` (`0.73s`)
- [x] **Portal público en vivo (\$0):** verificación directa de `https://enviali.vercel.app/` (`HTTP 200`), `/partials/nodos` (`HTTP 200`) y `/health` (`HTTP 200`).
- [x] **Alcance incremental y reglas del repositorio:** cero código adelantado de M3–M6 (`redis` y `nginx` permanecen planificados para Sprints 3–4), documentación de Entrega 2 en Markdown puro (sin archivos Word), cero menciones a dominios pagos, ramas intermedias legacy ni invocaciones CLI obsoletas.
- [x] **Trazabilidad GitHub Flow y releases previos:** PRs [`#20`](https://github.com/MateoG-2004/enviali/pull/20) (`#15`), [`#21`](https://github.com/MateoG-2004/enviali/pull/21) (`#16`), [`#22`](https://github.com/MateoG-2004/enviali/pull/22) (`#17`) y [`#23`](https://github.com/MateoG-2004/enviali/pull/23) (`#18`) revisados y mergeados en `main`; releases certificados previos [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) y [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura).

---

## Evidencia adicional (Links en GitHub y Vercel)

- **Carpeta de Entrega 2:** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-2
- **Informe técnico de Infraestructura (M2):** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-2/informe-infraestructura.md
- **Guía paso a paso en `README.md`:** https://github.com/MateoG-2004/enviali/blob/main/README.md
- **Orquestación de contenedores (`docker-compose.yml`):** https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml
- **Microservicios implementados:** [`services/central/`](https://github.com/MateoG-2004/enviali/tree/main/services/central) · [`services/ecommerce/`](https://github.com/MateoG-2004/enviali/tree/main/services/ecommerce) · [`portal_web/`](https://github.com/MateoG-2004/enviali/tree/main/portal_web)
- **Portal público desplegado (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

# Certificación de Entrega — Entrega 6: Patrones de diseño, escalabilidad y cierre final

**Módulo 6 — Patrones de diseño y escalabilidad · Integración Final (Capas M1–M6)**  
*Proxy de Caché compartido en Redis con invalidación explícita, Circuit Breaker (`pybreaker`) + Retry exponencial + fallback SQLite aislado, escalado horizontal stateless (`--scale central=3`) con bootstrap serializado (`pg_advisory_lock`), balanceo dinámico en Nginx Gateway HTTPS/TLS (`resolver 127.0.0.11`, `proxy_next_upstream`), pruebas de carga reproducibles con Locust y panel operativo M6 en `portal_web/`.*

---

## Datos generales

| Campo | Valor |
|---|---|
| **Grupo N°** | 10 |
| **Integrantes** | Mateo Agustin Gomes (`@MateoG-2004`, Leg. `177320` — Lead Developer M6) · Guillermo Gabriel Gimenez (`@gabexe`, Leg. `179794` — Reviewer / QA M6 + Diseñador UI `portal_web/`) |
| **Temática** | Logística y tracking de envíos (Temática #9) — *Enviali S.R.L.* |
| **Dominio / Repositorio** | https://github.com/MateoG-2004/enviali (Portal público gratuito: https://enviali.vercel.app) |
| **Área / Sector empresarial** | Movilidad y logística · E-commerce y última milla |
| **Tag / Release objetivo** | `v6-final` (`Latest`, sobre rama protegida `main`) |
| **Fecha de entrega** | 01/12/2026 |

---

## Checklist de la entrega (Auditoría QA en segunda máquina — Guillermo Gimenez)

| Requisito de la entrega | Cumple | Justificación breve / evidencia |
|---|---|---|
| Se aplicaron y documentaron al menos dos patrones de diseño distribuido. | [x] Sí | **1) Proxy de Caché Redis (`_RedisCacheProxy`)** en [`services/central/app.py`](https://github.com/MateoG-2004/enviali/blob/main/services/central/app.py): capa *cache-aside* compartida (`CACHE_TTL_SECONDS=60`) sobre `POST /api/v1/cotizar` y `GET /api/v1/envios/{tracking_code}`, invalidación explícita tras `commit` en `_aplicar_transicion_estado` (`PATCH .../estado` y `POST .../entregar`), métricas globales en Redis (`GET /api/v1/resiliencia/cache`) y degradación transparente ante caída de Redis.<br>**2) Circuit Breaker (`pybreaker`) + Retry Exponencial + Fallback SQLite (`_run_with_resilience`)** en [`services/ecommerce/app.py`](https://github.com/MateoG-2004/enviali/blob/main/services/ecommerce/app.py): `RETRY_MAX_ATTEMPTS=2` (`0.2s`, `0.4s`) solo para errores de red/`5xx` (sin reintentar `4xx`), `CB_FAIL_MAX=3`, `CB_RESET_TIMEOUT=15`, rechazo *fail-fast* (`HTTP 503 circuit_breaker_open`) y continuidad `HTTP 200` sobre SQLite local (`GET /replica/tracking/{tracking_code}`), expuesto vía `GET /resiliencia/circuit-breaker` y `GET /failover/status`. Complementados por **Reverse Proxy / Fachada** (`Nginx` `:8443` TLS 1.2+1.3) y **Observador distribuido** (`Redis Pub/Sub` `enviali:eventos:envios`), documentados en [`docs/entrega-6/informe-escalabilidad.md`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-6/informe-escalabilidad.md). |
| Se realizó y verificó la prueba de escalado horizontal (`1` vs `3` instancias detrás de balanceador). | [x] Sí | Nodo `central` stateless en [`docker-compose.yml`](https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml) sin puerto fijo en host (`expose: ["8000"]`) y bootstrap/seed serializado en PostgreSQL con `SELECT pg_advisory_lock(918273645)`. Balanceador [`infra/nginx/nginx.conf`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/nginx.conf) con `resolver 127.0.0.11 valid=5s ipv6=off;`, `proxy_next_upstream error timeout http_502 http_503 http_504` (`proxy_next_upstream_tries 3;`) y header `X-Upstream-Addr`. Verificado en vivo bajo `--scale central=3` (`9` contenedores `Up`): `GET /api/v1/registry/central` reportó `total: 3` (`048d6d06aafd`, `1225631d4484`, `ad14ffdfdce7`), `9` consultas consecutivas rotaron por `172.22.0.8:8000`, `172.22.0.9:8000` y `172.22.0.10:8000`, y `portal-web` mostró `"Central escalado · 3 réplicas activas"`. |
| Se ejecutó y documentó un test de carga reproducible con percentiles (`p95`/`p99`), throughput (`RPS`), errores y análisis de cuellos de botella. | [x] Sí | Suite aislada en [`loadtest/locustfile.py`](https://github.com/MateoG-2004/enviali/blob/main/loadtest/locustfile.py) (`locust>=2.32,<3.0`) ejecutada con `locustio/locust` (`2.47.0`) contra `https://gateway` validando la CA interna (`REQUESTS_CA_BUNDLE=/certs/enviali-ca.crt`, sin `verify=False`). Comparativa base en [`docs/entrega-6/informe-escalabilidad.md`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-6/informe-escalabilidad.md) (`1×`: `3.901` reqs, `134.19 RPS`, `p95=98 ms`, `p99=400 ms`, `hit_ratio=0.9951` vs `3×`: `4.230` reqs, `145.55 RPS`, `p95=33 ms`, `p99=97 ms`, `hit_ratio=0.9952`, `0.00%` errores) **reproducida independientemente en segunda máquina** (`-u 40 -r 10 -t 30s`, `0.00%` errores): `1×` (`4.404` reqs, `151.73 RPS`, `p95=18 ms`, `p99=67 ms`, `hit_ratio=0.9958`) vs `3×` (`4.372` reqs, `150.64 RPS`, `p95=17 ms`, **`p99=43 ms` (`-35.82%` en cola)**, `hit_ratio=0.9957`), confirmando cuellos de botella en `bcrypt` (`POST /api/v1/auth/login`) y operaciones no cacheadas sobre `postgres-central`. |
| El sistema resiste fallos parciales con degradación controlada y recuperación verificada en vivo. | [x] Sí | Al detener Central (`docker compose stop central`): `3` checkouts fallidos vía `retry` abrieron el Circuit Breaker en `tienda-1` (`GET /resiliencia/circuit-breaker` → `state: "open"`, `fail_counter: 3`, `opened_count: 1`); el `4.º` checkout cortó *fail-fast* (`HTTP 503 circuit_breaker_open`); `GET /tienda-1/replica/tracking/ENV-AA230A18` mantuvo lectura `HTTP 200` (`source: "sqlite_replica"`); `GET /tienda-1/failover/status` informó `mode: "failover_sqlite"` con resumen `circuit_breaker`; y `portal-web` (`/partials/circuit-breaker?store_id=all`, `/partials/failover`) mostró alerta `.anomaly-dot` en `HTTP 200`. Tras reiniciar `central`, `POST /tienda-1/replica/reconciliar` (`HTTP 200`) y la ventana `CB_RESET_TIMEOUT=15` restablecieron `state: "closed"` y `mode: "normal"`. |
| Integración completa de las seis capas (M1–M6), UI M6 operativa y portal público listo para demo en vivo. | [x] Sí | Capas M1–M6 integradas punta a punta: nodos Docker en `enviali-net`, REST síncrono + Redis Pub/Sub + control optimista (`409`), contratos OpenAPI `0.6.0` ([`contracts/central-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/central-openapi.json) `15` paths · [`contracts/ecommerce-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/ecommerce-openapi.json) `12` paths), Nginx HTTPS/TLS + Service Registry, JWT/RBAC/OTP + failover SQLite, y paneles M6 en [`portal_web/`](https://github.com/MateoG-2004/enviali/tree/main/portal_web) desplegados en **Vercel Hobby** (https://enviali.vercel.app respondiendo `HTTP 200` en las `7` rutas auditadas aun sin túnel). |

---

## Verificaciones adicionales de QA (Sprint 6 — Reproducibilidad desde cero y segunda máquina)

- [x] **Reproducibilidad limpia en segunda máquina (`01/12/2026` · `Docker 29.9.2` + `Docker Compose 5.6.1`):** ejecución de `cp .env.example .env && docker compose down -v && docker compose up --build -d --scale central=3` levantando **9 contenedores activos** (`postgres-central` `healthy`, `redis` `healthy`, `gateway` `healthy`, `central-1`, `central-2`, `central-3`, `tienda-1`, `tienda-2` y `portal-web`).
- [x] **Suites de pruebas automatizadas (`55 passed`) y chequeo estático:**
  - `docker compose exec -T --index=1 central python -m pytest -v` → **`16 passed`** (`test_cache_resiliencia.py` + `test_central.py` + `test_concurrencia.py` + `test_contratos_registry.py` + `test_seguridad.py`, paridad OpenAPI `0.6.0` `15` paths)
  - `docker compose exec -T tienda-1 python -m pytest -v` → **`18 passed`** (`test_auth_failover.py` + `test_circuit_breaker.py` + `test_contratos_discovery.py` + `test_ecommerce.py`, paridad OpenAPI `0.6.0` `12` paths)
  - `docker compose exec -T portal-web python -m pytest -v` → **`21 passed`** (regresión M2–M5 + 4 tests M6: métricas `/partials/cache`, estados `/partials/circuit-breaker`, indicador multi-réplica `/partials/registry` y segregación SSR por rol)
  - `node --check portal_web/static/js/portal.js` → salida `0` sin errores.
- [x] **Reproducción independiente de Locust en segunda máquina (`locustio/locust 2.47.0`, `-u 40 -r 10 -t 30s`, HTTPS `https://gateway` con CA real):**

| Métrica (`Aggregated` + clave en segunda máquina) | `1× central` (`run_1_stats.csv`) | `3× central` (`run_3_stats.csv`) | Observación técnica |
|---|---|---|---|
| **Peticiones completadas (CSV 30s)** | `4.404` | `4.372` | En un equipo con mayor capacidad de CPU que el de referencia, el `wait_time` (`0.1–0.4s`) acota ambos escenarios al techo de clientes (~`151 req/s`). |
| **Errores / Fallos HTTP** | `0` (`0.00%`) | `0` (`0.00%`) | Estabilidad total bajo TLS en Gateway y escalado horizontal. |
| **Throughput (`RPS`)** | `151.73 req/s` | `150.64 req/s` | Estable en el límite impuesto por `wait_time = between(0.1, 0.4)` con `40` usuarios. |
| **Latencia Mediana (`p50`) / Promedio (`Avg`)** | `3 ms` / `7.34 ms` | `3 ms` / `6.99 ms` | Las lecturas cacheadas (`/cotizar`, `/envios/[code]`) bajan a `2 ms` de mediana y `4 ms` `p95` con `3× central`. |
| **Latencia `p95` / `p99` global** | `18 ms` / `67 ms` | `17 ms` / **`43 ms`** | Reducción del **`-35.82%` en latencia de cola `p99`** al repartir workers entre `3` réplicas. |
| **Caché Redis (`hits / misses / hit_ratio`)** | `3.093 / 13` (`0.9958`) | `3.018 / 13` (`0.9957`) | Coincide con la corrida de referencia (`~99.5%` de aciertos). |
| **Cuellos de botella (`p50` / `p95`)** | `login`: `280 ms` / `300 ms` · `POST /envios`: `17 ms` / `27 ms` | `login`: `270 ms` / `290 ms` · `POST /envios`: `16 ms` / `26 ms` | Confirma que `bcrypt` (CPU-bound) y las escrituras/listados directos en `postgres-central` dominan fuera de Redis. |

- [x] **Invalidación explícita de caché Redis en vivo:**
  - En estado estacionario tras Locust (`hits=3.021`, `misses=16`, `invalidations=0`), una transición `PATCH /api/v1/envios/ENV-AA230A18/estado` (`DESPACHADO_TIENDA`, `version_esperada=1`) respondió `HTTP 200` (`version=2`) e incrementó `invalidations` a **`1`**. La lectura inmediata posterior (`GET /api/v1/envios/ENV-AA230A18`) atendida por otra réplica (`instance_id: 1225631d4484`) incrementó `misses` (`16 → 17`) y devolvió el estado fresco `DESPACHADO_TIENDA`.
- [x] **Portal público en vivo (\$0 · Vercel Hobby sobre `main` `0a32b05`, sin túnel activo):**
  - Verificadas las 7 rutas en `HTTP 200`: `GET https://enviali.vercel.app/` (`200`), `GET /health` (`200`, `{"status":"ok","service":"portal-web","hostname":"169.254.30.133"}`), `GET /partials/registry` (`200`), `GET /partials/cache` (`200`, degradación limpia `Degradado · Caché Redis no disponible (HTTP 503): ConnectError`), `GET /partials/circuit-breaker?store_id=all` (`200`), `GET /partials/failover` (`200`) y `GET /static/css/tokens.css` (`200`).
- [x] **Auditoría integral de prohibiciones sobre `main` (`0a32b05`):**
  - **Costo \$0 estricto:** cero servicios o dominios pagos en código, configuración y documentación.
  - **Documentación pura en Markdown (`docs/entrega-1/` a `docs/entrega-6/`):** cero archivos `.docx` en las entregas de proyecto (`docs/entrega-0/` conserva únicamente el archivo histórico `TP 00` de `v0-plan-proyecto`).
  - **Comandos Docker Compose v2:** cero usos del comando legacy `docker-compose` con guion en el repositorio.
  - **Validación TLS real:** cero usos de `verify=False` en servicios productivos, suites `pytest` y `loadtest/locustfile.py`.
- [x] **Trazabilidad GitHub Flow y releases del proyecto:**
  - PRs de Sprint 6 revisados y mergeados en `main` (`0a32b05`): [`#60`](https://github.com/MateoG-2004/enviali/pull/60) (`#57`, `f008f00`), [`#61`](https://github.com/MateoG-2004/enviali/pull/61) (`#55`, `7cf5895`), [`#62`](https://github.com/MateoG-2004/enviali/pull/62) (`#56`, `84c5ca7`) y [`#63`](https://github.com/MateoG-2004/enviali/pull/63) (`#58`, `0a32b05`). Cierre de Issue [`#59`](https://github.com/MateoG-2004/enviali/issues/59) y publicación final del release **`v6-final`** sobre `main`.
  - Releases certificados previos: [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) · [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) · [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura) · [`v3-comunicacion`](https://github.com/MateoG-2004/enviali/releases/tag/v3-comunicacion) · [`v4-middleware`](https://github.com/MateoG-2004/enviali/releases/tag/v4-middleware) · [`v5-seguridad`](https://github.com/MateoG-2004/enviali/releases/tag/v5-seguridad).

---

## Evidencia adicional (Links en GitHub y Vercel)

- **Carpeta de Entrega 6:** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-6
- **Informe de Patrones de Diseño, Escalabilidad y Pruebas de Carga Locust (M6):** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-6/informe-escalabilidad.md
- **Suite reproducible Locust:** [`loadtest/locustfile.py`](https://github.com/MateoG-2004/enviali/blob/main/loadtest/locustfile.py) · [`loadtest/requirements.txt`](https://github.com/MateoG-2004/enviali/blob/main/loadtest/requirements.txt)
- **Contratos OpenAPI 3.1 (`0.6.0`):** [`central-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/central-openapi.json) · [`ecommerce-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/ecommerce-openapi.json)
- **API Gateway TLS / Load Balancer y Orquestación:** [`infra/nginx/nginx.conf`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/nginx.conf) · [`docker-compose.yml`](https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml) · [`README.md`](https://github.com/MateoG-2004/enviali/blob/main/README.md)
- **Microservicios y suites M6 (`55 passed`):** [`services/central/`](https://github.com/MateoG-2004/enviali/tree/main/services/central) (`test_cache_resiliencia.py`) · [`services/ecommerce/`](https://github.com/MateoG-2004/enviali/tree/main/services/ecommerce) (`test_circuit_breaker.py`) · [`portal_web/`](https://github.com/MateoG-2004/enviali/tree/main/portal_web) (`test_portal.py`)
- **Portal público desplegado (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

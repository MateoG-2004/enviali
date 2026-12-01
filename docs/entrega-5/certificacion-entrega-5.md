# Certificación de Entrega — Entrega 5: Seguridad y confiabilidad

**Módulo 5 — Seguridad y confiabilidad en entornos distribuidos**  
*Autenticación JWT `HS256` + `bcrypt`, autorización RBAC multi-tenant con no repudio, doble check físico en depósito y validación OTP/PIN de 4 dígitos con `hmac.compare_digest`, cifrado HTTPS/TLS 1.2+1.3 con CA interna en Nginx Gateway (`:8443`), failover sin SPOF hacia réplicas SQLite con reconciliación post-fallo y análisis formal de amenazas STRIDE.*

---

## Datos generales

| Campo | Valor |
|---|---|
| **Grupo N°** | 10 |
| **Integrantes** | Guillermo Gabriel Gimenez (`@gabexe`, Leg. `179794` — Lead M5 + Diseñador UI `portal_web/`) · Mateo Agustin Gomes (`@MateoG-2004`, Leg. `177320` — Reviewer / QA M5) |
| **Temática** | Logística y tracking de envíos (Temática #9) — *Enviali S.R.L.* |
| **Dominio / Repositorio** | https://github.com/MateoG-2004/enviali (Portal público gratuito: https://enviali.vercel.app) |
| **Área / Sector empresarial** | Movilidad y logística · E-commerce y última milla |
| **Tag / Release de esta entrega** | `v5-seguridad` |
| **Fecha de entrega** | 30/11/2026 |

---

## Checklist de la entrega (Auditoría QA en segunda máquina — Mateo Gomes)

| Requisito de la entrega | Cumple | Justificación breve / evidencia |
|---|---|---|
| Hay autenticación de usuarios implementada. | [x] Sí | Autenticación **JWT `HS256` (`PyJWT`)** + hash **`bcrypt`** sobre tabla `usuarios` en PostgreSQL (`POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/usuarios` en [`services/central/app.py`](https://github.com/MateoG-2004/enviali/blob/main/services/central/app.py)), cliente automático `_CentralTokenProvider` con caché y auto-refresh en `401` en [`services/ecommerce/app.py`](https://github.com/MateoG-2004/enviali/blob/main/services/ecommerce/app.py), y cookie `enviali_token` `HttpOnly` + `SameSite=Lax` en [`portal_web/app.py`](https://github.com/MateoG-2004/enviali/blob/main/portal_web/app.py). |
| Hay autorización / control de acceso implementado (no todos los usuarios pueden todo). | [x] Sí | **RBAC estricto** (`ADMIN`, `TIENDA`, `CHOFER`) mediante `require_roles` y `_verificar_rbac_transicion`: aislamiento multi-tenant por `tienda_id`, no repudio derivando `actor_rol` del JWT, doble check físico (`DESPACHADO_TIENDA -> EN_TRANSITO`) restringido a `CHOFER`/`ADMIN`, validación **OTP/PIN de 4 dígitos** en tiempo constante (`hmac.compare_digest` → `403 invalid_otp`, sin exponer `otp_hash`), y segregación SSR por rol en [`portal_web/templates/index.html`](https://github.com/MateoG-2004/enviali/blob/main/portal_web/templates/index.html). |
| La comunicación entre componentes está cifrada en tránsito (HTTPS/TLS). | [x] Sí | Terminación **HTTPS/TLS 1.2 + 1.3** en Nginx API Gateway ([`infra/nginx/nginx.conf`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/nginx.conf) + [`infra/nginx/entrypoint-tls.sh`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/entrypoint-tls.sh)) en `:8443` con CA raíz interna (`Enviali Local Root CA`), HSTS, rechazo de TLS 1.1 y redirección `301` desde `:8090` (preservando `/gateway/health`); validación real mediante `ssl.create_default_context(cafile=...)` en `ecommerce` y `portal_web` (nunca `verify=False`), complementada por TLS público en **Vercel Hobby** y **Cloudflare Tunnel**. |
| Hay un mecanismo de replicación o recuperación ante fallos implementado y probado. | [x] Sí | Replicación asíncrona vía **Redis Pub/Sub** hacia SQLite aislado por tienda (`tienda-1`, `tienda-2`) verificada con caída física (`docker compose stop central`): `GET /tienda-1/failover/status` devuelve `mode: "failover_sqlite"`, `GET /tienda-1/replica/tracking/{code}` sigue sirviendo el estado (`ENTREGADO`, `version_central: 4`), `portal_web` degrada en `HTTP 200` (local y Vercel Hobby), y al recuperar Central `POST /tienda-1/replica/reconciliar` sincroniza vía HTTPS Gateway retornando a `mode: "normal"`. |
| Se incluyó un informe corto de amenazas consideradas (qué se protegió y de qué). | [x] Sí | Redactado en [`docs/entrega-5/informe-seguridad.md`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-5/informe-seguridad.md) con análisis formal **STRIDE** (*Spoofing*, *Tampering*, *Repudiation*, *Information Disclosure*, *Denial of Service*, *Elevation of Privilege*), tabla vector → componente → mitigación M5 → riesgo residual y evidencias reales de QA. |

---

## Verificaciones adicionales de QA (Sprint 5 — Reproducibilidad desde cero)

- [x] **Reproducibilidad limpia en segunda máquina (`30/11/2026` · Docker Compose con 7 contenedores activos):** `cp .env.example .env && docker compose down -v && docker compose up --build -d` (usando `PORTAL_PORT=18080` en host) con `postgres-central` (`healthy`), `redis` (`healthy`), `gateway` (`healthy`), `central`, `tienda-1`, `tienda-2` y `portal-web` en `Up`.
- [x] **Suites de pruebas automatizadas (`44 passed`) y chequeo estático:**
  - `docker compose exec -T central pytest -q` → **`13 passed`** (incluye `test_seguridad.py` + contratos OpenAPI `0.5.0` con `14` paths)
  - `docker compose exec -T tienda-1 pytest -q` → **`14 passed`** (incluye `test_auth_failover.py` + contratos OpenAPI `0.5.0` con `11` paths)
  - `docker compose exec -T portal-web pytest -q` → **`17 passed`** (8 tests M2–M4 preservados + 9 tests M5: paleta cálida, segregación SSR 4 roles, cookie `HttpOnly`, cotización, OTP `403`/`400`, failover/reconciliación, alta usuarios `201`/`403` y degradación `3/3` en `HTTP 200`)
  - `node --check portal_web/static/js/portal.js` → sin errores.
- [x] **Verificación HTTPS/TLS 1.2+1.3, RBAC, OTP y Failover en vivo:**
  - `GET http://localhost:8090/api/v1/registry` → `HTTP 301 Moved Permanently`; `GET http://localhost:8090/gateway/health` → `HTTP 200` (`tls: "enabled"`).
  - `curl --cacert /tmp/enviali-ca.crt -sI https://localhost:8443/gateway/health` → `HTTP 200 OK` + `Strict-Transport-Security: max-age=31536000; includeSubDomains`; `openssl s_client -connect localhost:8443 -tls1_1 </dev/null` → rechazado (`TLS11_REJECTED_OK`).
  - Flujo E2E vía Gateway `:8443` y UI `portal_web`: `401` sin token → login JWT → checkout `201` (`ENV-04CC3C0D` / `ENV-6D8C13EB`) → despacho `TIENDA` (`200`) → `403` RBAC (`TIENDA` → `EN_TRANSITO`) → doble check `CHOFER` (`200`) → OTP erróneo (`403 invalid_otp`) → OTP válido (`200 ENTREGADO`) → tracking público sin `otp_hash` y con `actor_rol: "CHOFER"`.
  - Failover y recuperación: `docker compose stop central` → `/tienda-1/failover/status` (`200`, `mode: "failover_sqlite"`), `/tienda-1/replica/tracking/...` (`200`), `/partials/failover` y `/partials/registry` (`200`); tras `start central`, `POST /tienda-1/replica/reconciliar` (`200`, `discovery_source: "redis_registry"`, `central_url: "https://gateway"`) recupera `mode: "normal"`.
- [x] **Portal público en vivo (\$0 · Vercel Hobby tras merge `#52` `545f7bb`):**
  - `GET https://enviali.vercel.app/`, `GET /partials/registry`, `GET /partials/failover`, `GET /health` (`{"status":"ok","service":"portal-web","hostname":"169.254.97.215"}`) y `GET /static/css/tokens.css` respondieron todos **`HTTP 200`** con la UI M5 activa y degradación limpia sin túnel.
- [x] **Alcance incremental y auditoría limpia:** cero código adelantado de M6 (`pybreaker`, Retry/Caché Redis, `--scale central=3` y Locust quedan para Sprint 6 `v6-final`), documentación en Markdown puro y cero menciones prohibidas en código, contratos y `docs/entrega-5/`.
- [x] **Trazabilidad GitHub Flow y releases previos:** PRs [`#50`](https://github.com/MateoG-2004/enviali/pull/50) (`#45`), [`#51`](https://github.com/MateoG-2004/enviali/pull/51) (`#46`), [`#52`](https://github.com/MateoG-2004/enviali/pull/52) (`#47`) y [`#53`](https://github.com/MateoG-2004/enviali/pull/53) (`#48`) revisados y mergeados en `main` (`8adbcb1`); releases certificados previos [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto), [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura), [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura), [`v3-comunicacion`](https://github.com/MateoG-2004/enviali/releases/tag/v3-comunicacion) y [`v4-middleware`](https://github.com/MateoG-2004/enviali/releases/tag/v4-middleware).

---

## Evidencia adicional (Links en GitHub y Vercel)

- **Carpeta de Entrega 5:** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-5
- **Informe de Seguridad, Análisis STRIDE y Evidencia de Recuperación ante Fallos (M5):** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-5/informe-seguridad.md
- **Contratos OpenAPI 3.1 (`0.5.0`):** [`central-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/central-openapi.json) · [`ecommerce-openapi.json`](https://github.com/MateoG-2004/enviali/blob/main/contracts/ecommerce-openapi.json)
- **API Gateway TLS y Orquestación:** [`infra/nginx/nginx.conf`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/nginx.conf) · [`infra/nginx/entrypoint-tls.sh`](https://github.com/MateoG-2004/enviali/blob/main/infra/nginx/entrypoint-tls.sh) · [`docker-compose.yml`](https://github.com/MateoG-2004/enviali/blob/main/docker-compose.yml) · [`README.md`](https://github.com/MateoG-2004/enviali/blob/main/README.md)
- **Microservicios y suites de seguridad:** [`services/central/`](https://github.com/MateoG-2004/enviali/tree/main/services/central) (`test_seguridad.py`) · [`services/ecommerce/`](https://github.com/MateoG-2004/enviali/tree/main/services/ecommerce) (`test_auth_failover.py`) · [`portal_web/`](https://github.com/MateoG-2004/enviali/tree/main/portal_web) (`test_portal.py`)
- **Portal público desplegado (Vercel Hobby):** https://enviali.vercel.app
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

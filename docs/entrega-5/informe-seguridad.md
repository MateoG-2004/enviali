# Entrega 5 — Informe de Seguridad, Confidencialidad y Recuperación ante Fallos (Módulo 5)

**Proyecto:** Enviali — Plataforma Distribuida de Logística y Tracking de Envíos  
**Asignatura:** Programación Distribuida y Componentes · Grupo N° 10 · Temática #9 (*Logística y tracking de envíos*)  
**Enfoque de evaluación:** *Que el sistema contemple formalmente qué ocurre cuando un actor ataca un endpoint, intercepta tráfico o falla un nodo crítico, no solo el camino feliz.*

---

## 1. Datos Generales y Objetivo de Entrega 5

| Campo | Detalle |
|---|---|
| **Integrantes y rol en Sprint 5 (M5)** | **Guillermo Gabriel Gimenez** (`@gabexe`, Leg. `179794`) — Lead Developer M5 + Diseñador UI `portal_web` · **Mateo Agustin Gomes** (`@MateoG-2004`, Leg. `177320`) — Reviewer / QA M5 |
| **Tag / Release objetivo** | `v5-seguridad` (sobre rama protegida `main`) |
| **Fecha de entrega** | 30/11/2026 |
| **Repositorio GitHub** | https://github.com/MateoG-2004/enviali |
| **Portal Web Público (\$0 · Vercel Hobby)** | https://enviali.vercel.app (`Root Directory = portal_web`) |
| **Tablero Scrum (GitHub Projects)** | https://github.com/users/MateoG-2004/projects/1 |
| **Releases previos certificados** | [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) · [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) · [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura) · [`v3-comunicacion`](https://github.com/MateoG-2004/enviali/releases/tag/v3-comunicacion) · [`v4-middleware`](https://github.com/MateoG-2004/enviali/releases/tag/v4-middleware) |

La **Entrega 5** incorpora las cuatro capacidades exigidas por el Módulo 5 y `TP 05`: **autenticación de usuarios (JWT + bcrypt)**, **control de acceso basado en roles (RBAC) + aislamiento multi-tenant + doble check + OTP/PIN**, **cifrado en tránsito (HTTPS/TLS 1.2+1.3 con CA interna en Nginx + Vercel/Cloudflare)** y **recuperación ante fallos probada sin SPOF**, acompañadas por un **análisis formal de amenazas STRIDE**.

---

## 2. Arquitectura de Seguridad y Controles Implementados

### 2.1 Autenticación JWT `HS256` + `bcrypt` y Gestión de Sesión

- **Almacén de identidades en PostgreSQL (`central`):** tabla `usuarios` con contraseña almacenada mediante **`bcrypt`** (`bcrypt.hashpw` / `bcrypt.checkpw`), estado `activo`, `rol` (`ADMIN`, `TIENDA`, `CHOFER`) y `tienda_id` opcional.
- **Emisión y validación de tokens (`services/central/app.py`):**
  - `POST /api/v1/auth/login`: verifica credenciales contra `bcrypt` y emite un **JWT `HS256`** (`PyJWT`) con claims `sub` (email), `uid`, `rol`, `tienda_id`, `iat` y `exp` (`JWT_EXPIRE_MINUTES`, por defecto `60`).
  - `GET /api/v1/auth/me` y `POST /api/v1/auth/usuarios` (exclusivo `ADMIN`): validan el token Bearer JWT mediante `get_current_user` y confirman en PostgreSQL que el usuario siga existiendo y activo (`HTTP 401` ante cabecera faltante, firma inválida o expiración).
  - **Comunicación servicio-a-servicio (`services/ecommerce/app.py`):** `_CentralTokenProvider` autentica automáticamente a cada tienda (`tienda1@enviali.local`, `tienda2@enviali.local`) con caché en memoria protegido por `asyncio.Lock` y renovación automática una vez ante `HTTP 401` (`_authorized_central_request`).
- **Sesión web segura (`portal_web/app.py`):**
  - `POST /acciones/login` guarda el JWT en cookie **`enviali_token`** con **`httponly=True`**, **`samesite="lax"`** y `secure=_is_https_request(request)` (activado automáticamente tras HTTPS en Vercel/proxy), evitando la exposición del token a JavaScript en navegador.
  - La renderización SSR (`index.html`) segrega paneles por rol (`PUBLIC`, `TIENDA`, `CHOFER`, `ADMIN`) validando la cookie contra `/api/v1/auth/me` en servidor.

### 2.2 Autorización RBAC, Multi-Tenant, No Repudio y Validación OTP/PIN

| Endpoint / Operación | Roles autorizados | Regla de autorización e integridad | Respuesta ante violación |
|---|---|---|---|
| `GET /health*`, `/info`, `/api/v1/registry*`, `POST /api/v1/auth/login`, `POST /api/v1/cotizar`, `GET /api/v1/envios/{tracking_code}` | Público | Endpoints de salud, login, cotización y tracking público. **Nunca expone `otp_hash`**. | `404` / `422` según contrato |
| `POST /api/v1/auth/usuarios` | `ADMIN` | Alta de nuevos usuarios y asignación de rol/`tienda_id`. | `401` sin JWT · `403` otros roles |
| `POST /api/v1/envios` | `TIENDA` (solo propio `tienda_id`) o `ADMIN` | Impide que una tienda cree envíos a nombre de otra (**aislamiento multi-tenant**). Genera `otp_pin` aleatorio (`secrets.randbelow(10000)`) y guarda únicamente su digest SHA-256 en `otp_hash`. | `403` si `tienda_id` no coincide |
| `GET /api/v1/envios` | `ADMIN`, `CHOFER`, `TIENDA` | `ADMIN` y `CHOFER` listan hasta 50 envíos globales; `TIENDA` filtra estrictamente por `Envio.tienda_id == current_user.tienda_id`. | `401` / `403` |
| `PATCH /api/v1/envios/{code}/estado` (`CREADO -> DESPACHADO_TIENDA`) | `TIENDA` propietaria o `ADMIN` | Despacho en origen con control optimista `WHERE tracking_code = :code AND version = :version_esperada`. | `403` otra tienda o `CHOFER` · `409` versión obsoleta |
| `PATCH /api/v1/envios/{code}/estado` (`DESPACHADO_TIENDA -> EN_TRANSITO`) | `CHOFER` o `ADMIN` | **Doble check físico en depósito** antes de salir a ruta. | `403` si intenta `TIENDA` |
| `POST /api/v1/envios/{code}/entregar` (o `PATCH .../estado` a `ENTREGADO`) | `CHOFER` o `ADMIN` + **`otp_pin` 4 dígitos** | Verifica el PIN en tiempo constante (`hmac.compare_digest(actual.otp_hash, pin_hash)`). | `403` `invalid_otp` si falta o no coincide |
| Bitácora `HistorialEstado.actor_rol` | Todos los cambios autenticados | **No repudio:** `actor_rol` se extrae siempre de `current_user.rol` (JWT verificado), ignorando cualquier valor enviado en el payload HTTP. | N/A (forzado en servidor) |

### 2.3 Cifrado en Tránsito (HTTPS/TLS 1.2 + 1.3 con CA Interna y TLS Público)

```mermaid
flowchart LR
    USR["Navegador / Cliente"] -->|HTTPS público TLS 1.2/1.3| VER["Vercel Hobby (enviali.vercel.app)\nportal_web (FastAPI + SSR + cookie HttpOnly)"]
    VER -->|HTTPS vía Cloudflare Tunnel en demos| GW["gateway Nginx (:8443 TLS 1.2/1.3 · :8090 -> 301)"]
    T1["tienda-1 / tienda-2\nssl.create_default_context(cafile=/certs/enviali-ca.crt)"] -->|HTTPS interno :443| GW
    PW["portal-web local\nSSL_CERT_FILE=/certs/enviali-ca.crt"] -->|HTTPS interno :443| GW
    GW -->|HTTP red aislada enviali-net| CEN["central (:8000 · FastAPI 0.5.0)"]
```

- **Terminación TLS en API Gateway (`infra/nginx/entrypoint-tls.sh` + `infra/nginx/nginx.conf`):**
  - Al iniciar, `gateway` genera una **CA raíz interna** (`Enviali Local Root CA`, `enviali-ca.crt` en volumen de solo lectura para los clientes internos) y firma el certificado del servidor (`gateway.crt` con SAN `DNS:gateway,DNS:localhost,IP:127.0.0.1`).
  - Puerto `:8443` (mapeado a `:443`): habilita únicamente **`TLSv1.2`** y **`TLSv1.3`**, con `ssl_prefer_server_ciphers on`, header **`Strict-Transport-Security: max-age=31536000; includeSubDomains`**, `X-Content-Type-Options: nosniff` y `X-Frame-Options: DENY`.
  - Puerto `:8090` (mapeado a `:80`): redirige todo el tráfico de API mediante **`HTTP 301 Moved Permanently`** hacia `https://$host$request_uri`, conservando únicamente `GET /gateway/health` en HTTP plano para el healthcheck local del contenedor.
- **Verificación real de certificados (sin `verify=False`):** tanto `services/ecommerce/app.py` (`build_tls_verify`) como `portal_web/app.py` (`_build_tls_verify`) construyen `ssl.create_default_context(cafile=...)` apuntando a `/certs/enviali-ca.crt` (`TLS_CA_CERT` / `SSL_CERT_FILE`).

### 2.4 Replicación, Failover sin SPOF y Reconciliación Post-Fallo

- **Lectura resiliente ante caída de Central:** si `central` cae (`docker compose stop central`), `tienda-1` y `tienda-2` siguen respondiendo `GET /health`, `GET /replica/tracking/{tracking_code}` y `GET /failover/status` (`mode="failover_sqlite"`, `central_available=False`, `failover_active=True`) directamente desde su SQLite aislado.
- **Reconciliación explícita al recuperarse Central:** al volver `central`, `POST /replica/reconciliar` en `ecommerce` (y `/acciones/reconciliar` en `portal_web`) consulta `GET /api/v1/envios` autenticado con JWT vía HTTPS Gateway y aplica el replay causal (`incoming_version > version_central`) sobre `tracking_replicas`.
- **Degradación limpia en Vercel Hobby (`$0`):** cuando `portal_web` corre en la nube sin túnel activo o con Central caído, `/`, `/partials/nodos`, `/partials/registry`, `/partials/failover` y `/health` responden siempre **`HTTP 200`** mostrando el estado degradado sin exponer tracebacks.

---

## 3. Análisis Formal de Amenazas (Modelo STRIDE)

| Categoría STRIDE | Amenaza / Vector considerado | Componente afectado | Mitigación implementada en M5 | Riesgo residual y evolución M6 |
|---|---|---|---|---|
| **S — Spoofing** *(Suplantación)* | Uso de credenciales falsas, tokens alterados/expirados o suplantación del `actor_rol` / `tienda_id` en el JSON de despacho o alta. | `central`, `ecommerce`, `portal_web` | Contraseñas hasheadas con `bcrypt`, JWT firmado `HS256` con expiración, verificación contra tabla `usuarios` activa en BD, validación `tienda_id` en servidor y derivación forzada de `actor_rol` desde el JWT. | En entornos productivos se debe rotar `JWT_SECRET` por gestor de secretos y usar tokens de corta vida con *refresh tokens*. |
| **T — Tampering** *(Manipulación)* | Modificación en tránsito de payloads/estados/tokens o sobreescritura concurrente de un envío. | Red entre clientes, Gateway y Central | Cifrado TLS 1.2/1.3 en `:8443` con verificación estricta de CA (`cafile`), redirección `301` desde `:8090`, validación Pydantic v2 (`422`) y control optimista por columna `version` (`409 Conflict`). | El tráfico interno Gateway→Central viaja en `enviali-net` privada; en despliegues multi-host se extendería mTLS extremo a extremo. |
| **R — Repudiation** *(Repudio)* | Un operador o tienda niega haber despachado o marcado como entregado un envío. | `central` (`HistorialEstado`) | Registro inmutable en `historial_estados` con `estado_anterior`, `estado_nuevo`, `version_resultante`, `timestamp` UTC y `actor_rol` extraído del JWT verificado + email del usuario autenticado. | Centralizar logs estructurados fuera del contenedor para retención auditable a largo plazo. |
| **I — Information Disclosure** *(Divulgación)* | Filtración del `otp_hash` / `otp_pin`, exposición de envíos entre tiendas competidoras o robo del JWT desde JS (XSS). | `central`, `portal_web` | `EnvioResponse` excluye `otp_hash` (el `otp_pin` solo se devuelve al crear el envío); `GET /api/v1/envios` aísla por `tienda_id`; cookie `enviali_token` marcada `HttpOnly` + `SameSite=Lax`; rechazo de TLS 1.0/1.1. | Sin WAF externo ni rotación automática de CA; en producción pública usar certificados LetsEncrypt/Cloudflare (ya cubierto en Vercel/Tunnel). |
| **D — Denial of Service** *(Denegación de servicio)* | Caída del Nodo Central bloqueando consultas de tracking o saturación por reintentos/picos de tráfico. | `central`, `ecommerce`, `portal_web` | Réplicas locales SQLite alimentadas por Redis Pub/Sub (`GET /replica/tracking/{code}`), reconciliación post-fallo, timeouts cortos en Nginx (`3s`/`10s`) y degradación limpia `HTTP 200` en `portal_web`. | **Sprint 6 (`v6-final`)** añadirá **Circuit Breaker (`pybreaker`)**, **Retry con backoff / Caché Redis**, escalado horizontal `--scale central=3` y pruebas de estrés con **Locust**. |
| **E — Elevation of Privilege** *(Elevación de privilegios)* | Una tienda intenta confirmar recepción en depósito (`EN_TRANSITO`), entregar sin OTP válido o crear usuarios administradores; o un usuario ve paneles de otro rol. | `central`, `portal_web` | `require_roles` + `_verificar_rbac_transicion` (`403`), comparación `hmac.compare_digest` del OTP (`403 invalid_otp`), `POST /api/v1/auth/usuarios` exclusivo `ADMIN` y segregación SSR en `portal_web` por rol validado en servidor. | En M6 se pueden agregar políticas de rate limiting por IP/usuario en Nginx sobre `/api/v1/auth/login`. |

---

## 4. Evidencias de Verificación QA en Segunda Máquina (`@MateoG-2004`)

Todas las verificaciones se ejecutaron de forma reproducible sobre los PRs integrados en `main` (`#50`, `#51` y `#52`) con stack limpio (`cp .env.example .env && docker compose down -v && docker compose up --build -d`, usando `PORTAL_PORT=18080` por puerto `8080` ocupado en el host):

### 4.1 Suites automatizadas (`44 passed`) y contratos OpenAPI `0.5.0`

- **`central` (`docker compose exec -T central pytest -q`):** **`13 passed`** (cubre `test_central.py`, `test_concurrencia.py`, `test_contratos_registry.py` y `test_seguridad.py` — paridad con [`contracts/central-openapi.json`](../../contracts/central-openapi.json), `14` paths, versión `0.5.0`).
- **`tienda-1` (`docker compose exec -T tienda-1 pytest -q`):** **`14 passed`** (cubre `test_ecommerce.py`, `test_contratos_discovery.py` y `test_auth_failover.py` — paridad con [`contracts/ecommerce-openapi.json`](../../contracts/ecommerce-openapi.json), `11` paths, versión `0.5.0`).
- **`portal-web` (`docker compose exec -T portal-web pytest -q`):** **`17 passed`** (preserva los 8 tests M2–M4 + 9 tests M5: paleta/activos cálidos, segregación SSR de 4 roles, cookie `HttpOnly`, cotización volumétrica, OTP válido/inválido `403`/`400`, parciales operativos, failover/reconciliación SQLite, alta de usuarios `201`/`403` y degradación `HTTP 200` con `3/3` nodos caídos).
- **Chequeo estático JS:** `node --check portal_web/static/js/portal.js` ejecutado sin errores.

### 4.2 Verificación HTTPS/TLS 1.2+1.3, RBAC, OTP y Failover en vivo

1. **TLS y redirección en Nginx Gateway:**
   - `curl -sI http://localhost:8090/api/v1/registry` → **`HTTP/1.1 301 Moved Permanently`** hacia `https://...`.
   - `curl -s http://localhost:8090/gateway/health` → **`HTTP 200`** (`{"status":"ok","service":"nginx-gateway","tls":"enabled","version":"0.5.0"}`).
   - `curl --cacert /tmp/enviali-ca.crt -sI https://localhost:8443/gateway/health` → **`HTTP/1.1 200 OK`** con **`Strict-Transport-Security: max-age=31536000; includeSubDomains`** y `X-Content-Type-Options: nosniff`.
   - `openssl s_client -connect localhost:8443 -tls1_1 </dev/null` → **rechazado** (`TLS11_REJECTED_OK`).
2. **Flujo completo JWT + RBAC + doble check + OTP (API Gateway `:8443` y UI `portal_web`):**
   - `POST /api/v1/envios` sin token Bearer → **`HTTP 401`**.
   - Login JWT `tienda1@enviali.local` y `chofer@enviali.local` → **`HTTP 200`**; `POST /tienda-1/checkout` → **`HTTP 201`** (`ENV-04CC3C0D` en prueba API y `ENV-6D8C13EB` en prueba UI, sin exponer `otp_hash`).
   - `TIENDA` despacha a `DESPACHADO_TIENDA` (`200`), pero al intentar `EN_TRANSITO` recibe **`HTTP 403`** (RBAC).
   - `CHOFER` ejecuta el doble check a `EN_TRANSITO` (`200`), falla al intentar entregar con OTP erróneo (**`HTTP 403` `invalid_otp`**), y confirma **`ENTREGADO`** (`200`, `v4`) al ingresar el OTP válido.
   - `GET /api/v1/envios/ENV-04CC3C0D` devuelve el historial público con `actor_rol: "CHOFER"` y sin `otp_hash`.
   - Segregación SSR verificada en `portal_web`: `PUBLIC` (`['track', 'status']`), `TIENDA` (`['store-shipments', 'store-new', 'store-replica']`), `CHOFER` (`['driver-deliveries', 'driver-search']`) y `ADMIN` (`['admin-shipments', 'admin-infra', 'admin-users']`) usando cookie `enviali_token` `HttpOnly`.
3. **Failover sin SPOF y reconciliación post-fallo:**
   - Tras `docker compose stop central`: `GET /tienda-1/failover/status` respondió **`HTTP 200`** (`mode: "failover_sqlite"`, `central_available: false`, `failover_active: true`), `GET /tienda-1/replica/tracking/ENV-04CC3C0D` respondió **`HTTP 200`** (`estado_actual: "ENTREGADO"`, `version_central: 4`), y en `portal_web` `/partials/failover`, `/partials/tracking` y `/partials/registry` degradaron en **`HTTP 200`**.
   - Tras `docker compose start central`: `POST /tienda-1/replica/reconciliar` (y `/acciones/reconciliar` en UI) respondió **`HTTP 200`** (`discovery_source: "redis_registry"`, `central_url: "https://gateway"`) y `failover/status` volvió a `mode: "normal"`.
4. **Portal público desplegado en Vercel Hobby (`https://enviali.vercel.app`, 30/11/2026 tras merge de `#52` `545f7bb`):**
   - `GET /`, `GET /partials/registry`, `GET /partials/failover`, `GET /health` (`{"status":"ok","service":"portal-web","hostname":"169.254.97.215"}`) y `GET /static/css/tokens.css` respondieron todos **`HTTP 200`** con la UI M5 activa y degradación limpia sin túnel.

---

## 5. Trazabilidad GitHub Flow y Alcance Incremental

- **PRs técnicos de Sprint 5 integrados en `main`:**
  - Issue `#45` → [`PR #50`](https://github.com/MateoG-2004/enviali/pull/50) (`@gabexe`, revisado/mergeado por `@MateoG-2004`): JWT `HS256` + `bcrypt`, RBAC multi-tenant, doble check, OTP en `central` (`0.5.0`) y Nginx TLS 1.2/1.3 con CA interna.
  - Issue `#46` → [`PR #51`](https://github.com/MateoG-2004/enviali/pull/51) (`@gabexe`, revisado/mergeado por `@MateoG-2004`): validación TLS CA real, `_CentralTokenProvider`, `POST /replica/reconciliar` y `GET /failover/status` en `ecommerce` (`0.5.0`).
  - Issue `#47` → [`PR #52`](https://github.com/MateoG-2004/enviali/pull/52) (`@gabexe`, revisado/mergeado por `@MateoG-2004`): rediseño UI en `portal_web/`, segregación SSR por roles, login `HttpOnly`, vistas OTP/failover y suite `17 passed`.
- **Documentación y cierre de Entrega 5 (`@MateoG-2004`):**
  - Issue `#48` (`feature/m5-informe-seguridad-y-readme`): este informe y actualización de [`README.md`](../../README.md).
  - Issue `#49`: auditoría final `5/5` de `TP 05`, `docs/entrega-5/certificacion-entrega-5.md` y publicación del release oficial **`v5-seguridad`**.
- **Alcance reservado para Sprint 6 (`v6-final`):** **Circuit Breaker (`pybreaker`)**, **Retry / Caché Redis**, balanceo `--scale central=3` en Nginx y pruebas de carga con **Locust**.

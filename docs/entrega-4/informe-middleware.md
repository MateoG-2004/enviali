# Entrega 4 — Informe de Middleware, Contratos y Descubrimiento de Servicios (Módulo 4)

**Proyecto:** Enviali — Plataforma Distribuida de Logística y Tracking de Envíos  
**Asignatura:** Programación Distribuida y Componentes · Grupo N° 10 · Temática #9 (*Logística y tracking de envíos*)  
**Vista de Kruchten profundizada:** Vista de Desarrollo (*Middleware, Serialización, Contratos OpenAPI y Service Discovery*)  

---

## 1. Datos Generales y Objetivo de Entrega 4

| Campo | Detalle |
|---|---|
| **Integrantes y rol en Sprint 4 (M4)** | **Mateo Agustin Gomes** (`@MateoG-2004`, Leg. `177320`) — Lead Developer M4 · **Guillermo Gabriel Gimenez** (`@gabexe`, Leg. `179794`) — Reviewer / QA M4 |
| **Tag / Release objetivo** | `v4-middleware` (sobre rama protegida `main`) |
| **Fecha de entrega** | 29/11/2026 |
| **Repositorio GitHub** | https://github.com/MateoG-2004/enviali |
| **Portal Web Público (\$0 · Vercel Hobby)** | https://enviali.vercel.app (`Root Directory = portal_web`) |
| **Tablero Scrum (GitHub Projects)** | https://github.com/users/MateoG-2004/projects/1 |
| **Releases previos certificados** | [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) · [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) · [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura) · [`v3-comunicacion`](https://github.com/MateoG-2004/enviali/releases/tag/v3-comunicacion) |

La **Entrega 4** evalúa que los componentes de Enviali estén **desacoplados mediante contratos explícitos y descubrimiento dinámico**, y no por acuerdos informales entre los integrantes del equipo. Sobre la base multi-nodo de M2 y los canales síncrono/asíncrono de M3, se incorporan contratos formales **OpenAPI 3.1**, validación estricta Pydantic v2, **Nginx** como API Gateway unificado, un **Service Registry dinámico en Redis con TTL/heartbeat**, descubrimiento *client-side* y *server-side*, y sondas diferenciadas **`/health/live`** vs. **`/health/ready`**.

---

## 2. Propósito del Middleware, Serialización y Falacias Distribuidas (`Modulo-4-Middleware` · Tema 1)

El **middleware** actúa como la capa genérica ubicada entre la lógica de negocio y la red para encapsular serialización, enrutamiento, validación de contratos, timeouts y localización de instancias.

### 2.1 Elección de serialización: JSON + REST vs. Protocol Buffers + gRPC

| Criterio | JSON sobre HTTP/REST *(adoptado en M4)* | Protocol Buffers + gRPC | Decisión en Enviali |
|---|---|---|---|
| **Interoperabilidad** | Legible por humanos y nativo en navegadores, `curl`, HTMX, Vercel Hobby y `FastAPI`. | Requiere compilación `.proto`, HTTP/2 estricto y clientes generados. | **JSON + REST** permite consumir las APIs desde `portal_web`, Vercel y tiendas sin acoplar compiladores externos. |
| **Contrato formal** | Esquema declarativo **OpenAPI 3.1** + **Pydantic v2** autogenerado e inspeccionable vía `/docs` y `/openapi.json`. | Esquema binario tipado en archivos `.proto` con `protoc`. | Los esquemas exportados en [`contracts/`](../../contracts/) documentan formalmente entradas, salidas y errores (`404`, `409`, `422`, `503`). |
| **Rendimiento / Tamaño** | Payload textual ligeramente mayor, más que suficiente para órdenes logísticas y tracking. | Serialización binaria compacta de baja latencia sobre HTTP/2. | **Alternativa reservada:** solo se justificaría gRPC si en el futuro existiera tráfico binario masivo interno entre servicios centralizados. |

### 2.2 Mitigación de las 8 Falacias de la Computación Distribuida (L. Peter Deutsch)

| Falacia | Riesgo real en un sistema distribuido | Cómo lo mitiga Enviali en M4 |
|---|---|---|
| **1. La red es confiable** | Timeouts o caídas transitorias entre contenedores o enlaces de red. | `proxy_connect_timeout 3s` y `proxy_read_timeout 10s` en Nginx; `HTTP 503` controlado en `/checkout`; lectura resiliente desde SQLite local si cae Central. |
| **2. La latencia es cero** | Bloquear operaciones esperando respuestas lentas de tiendas remotas. | Cotización/alta síncrona acotada por timeout (`httpx`), mientras los cambios de estado se difunden asíncronamente por **Redis Pub/Sub**. |
| **3. El ancho de banda es infinito** | Payloads redundantes o polling ilimitado de listas completas. | Respuestas tipadas acotadas (ej. límite de 50 envíos en `/api/v1/envios`), filtros por `tienda_id` y refresco bajo demanda HTMX en `portal_web`. |
| **4. La red es segura** | Exposición de servicios internos o credenciales sin control de borde. | Gateway Nginx como único punto de entrada HTTP unificado (`:8090`), preparando la terminación TLS/JWT/OTP en M5 (`v5-seguridad`). |
| **5. La topología no cambia** | Hardcodear IPs o asumir instancias fijas al reiniciar o mover contenedores. | `resolver 127.0.0.11 valid=10s ipv6=off;` en Nginx + **Service Registry en Redis** (`enviali:registry:*` con TTL `15s`) y discovery en `ecommerce`. |
| **6. Hay un solo administrador** | Equipos o servicios modificando contratos internos sin coordinarse. | Desacople estricto por esquema en [`contracts/central-openapi.json`](../../contracts/central-openapi.json) y [`contracts/ecommerce-openapi.json`](../../contracts/ecommerce-openapi.json) validado en CI/pytest. |
| **7. El costo de transporte es cero** | Ignorar sobrecarga de marshalling y saltos extra por proxy. | Validación Pydantic v2 en C/Rust (`pydantic-core`), keep-alive en Nginx y caché/circuit-breaker planificados para M6. |
| **8. La red es homogénea** | Clientes y servicios asumiendo tipos implícitos o formatos propietarios. | Contratos estándar **HTTP/1.1 + JSON + OpenAPI 3.1 + RFC ISO-8601**, desacoplados del lenguaje o motor SQLite/PostgreSQL interno. |

---

## 3. Modelos de Componentes (`Modulo-4-Middleware` · Tema 2)

| Modelo de componente | Mecánica principal | Ventajas y límites | Aplicación en Enviali |
|---|---|---|---|
| **Objetos remotos (ej. Java RMI)** | Invocación de métodos sobre referencias remotas mediante stubs/skeletons acoplados al lenguaje. | Oculta el límite de red; alto acoplamiento de runtime (mismo ecosistema JVM) y ciclo de vida rígido. | **Descartado:** acoplaría cliente y servidor como si la llamada remota fuera local. |
| **Servicios (REST / HTTP)** | Unidades autónomas sin estado de sesión compartido que exponen capacidades por contrato explícito de red. | Desacopla implementación interna, lenguaje y base de datos del consumidor; escalable y auditable. | **Adoptado** en `central` (`PostgreSQL`), `tienda-1`/`tienda-2` (`SQLite`) y `portal-web` sobre OpenAPI 3.1. |
| **Actor Model (Akka / Erlang)** | Entidades aisladas con estado privado y *mailbox* secuencial sin memoria compartida. | Evita locks internos por actor; requiere runtime especializado por actores. | **No adoptado:** la consistencia compartida multi-instancia se resuelve con control optimista `version` (`409`) en PostgreSQL. |
| **Publish / Subscribe** | Productores publican eventos a un canal lógico; suscriptores filtran y procesan sin conocerse entre sí. | Desacople espacial y temporal; tolera caídas o reinicios sin bloquear al emisor. | **Adoptado junto a REST:** canal `enviali:eventos:envios` en Redis para replicar tracking hacia SQLite local. |

Enviali combina **Servicios REST** (interacción síncrona gobernada por contrato OpenAPI) con **Publish/Subscribe** (propagación asíncrona idempotente), logrando que modificar tablas internas o lógica de cálculo en `central` o en `ecommerce` no rompa a ningún consumidor externo mientras respete el contrato público.

---

## 4. Interoperabilidad, Contratos OpenAPI y Versionado (`Modulo-4-Middleware` · Tema 3)

### 4.1 Contrato de interfaz vs. descripción de servicio

- **Descripción de servicio:** enumera endpoints y formato legible para descubrir capacidades en tiempo de desarrollo o integración (`/docs` Swagger UI, `/redoc`).
- **Contrato de interfaz:** obligación formal de estructura, tipos, restricciones y códigos de error (`200`, `201`, `400`, `404`, `409`, `422`, `503`). En Enviali M4 todos los endpoints de `services/central/app.py` y `services/ecommerce/app.py` declaran `response_model=...` en Pydantic v2 y etiquetas `OPENAPI_TAGS` con versión **`0.4.0`**.
- **Verificación automatizada sin acuerdos informales:** los archivos [`contracts/central-openapi.json`](../../contracts/central-openapi.json) (`10` paths) y [`contracts/ecommerce-openapi.json`](../../contracts/ecommerce-openapi.json) (`9` paths) están versionados en el repositorio; los tests `test_openapi_contract_and_strict_422_validation` (`central`) y `test_openapi_contract_and_422_validation` (`ecommerce`) fallan inmediatamente si `app.openapi()` diverge del contrato publicado o si un payload inválido no es rechazado con `HTTP 422`.

### 4.2 Estrategia de versionado y compatibilidad de contratos

- **Cambios compatibles (*backwards-compatible*):** mantener el prefijo `/api/v1/` al agregar campos opcionales con valor por defecto (por ejemplo, `discovery_source: str = "fallback_config"` en `CheckoutResponse` y `version: str = "0.4.0"` en `InfoResponse`) o nuevos endpoints aditivos (`/health/live`, `/health/ready`, `/api/v1/registry`), conservando `GET /health` idéntico para clientes M2/M3 y Vercel Hobby.
- **Cambios disruptivos (*breaking changes*):** renombrar o eliminar campos obligatorios o modificar semántica de parámetros exige publicar un nuevo prefijo (`/api/v2/`) conviviendo temporalmente con `/api/v1/`.

### 4.3 Comparativa de estándares de contrato

| Enfoque | Formato de contrato | Transporte habitual | Trade-off en Enviali M4 |
|---|---|---|---|
| **REST + OpenAPI** *(elegido)* | JSON / YAML (OpenAPI 3.1) | HTTP/1.1 + JSON | Generación nativa en FastAPI, Swagger interactivo inmediato en `:8090/docs` y compatibilidad directa con HTMX y `curl`. |
| **gRPC + Protobuf** | IDL `.proto` | HTTP/2 binario | Menor payload en red, pero más complejidad de proxy/navegador y build adicional innecesario en esta etapa. |
| **SOAP + WSDL** | XML / WSDL + XSD | HTTP + XML | Contratos estrictos pero verbosidad elevada y ecosistema pesado frente a microservicios Python modernos. |

---

## 5. Descubrimiento de Servicios y Healthchecks (`Modulo-4-Middleware` · Tema 4)

### 5.1 Patrón combinado: Server-Side (Nginx Gateway) + Client-Side (Redis Registry)

1. **Descubrimiento del lado del servidor (*Server-Side Discovery*):**
   - El contenedor **`gateway`** (`nginx:1.27-alpine` en `infra/nginx/nginx.conf`, puerto `${GATEWAY_PORT:-8090}:80`) centraliza el enrutamiento externo hacia `/api/v1/`, `/docs`, `/redoc`, `/openapi.json`, `/central/`, `/tienda-1/` y `/tienda-2/`.
   - Configura **`resolver 127.0.0.11 valid=10s ipv6=off;`** y variables por upstream (`set $central_upstream http://central:8000;`, etc.) para resolver dinámicamente sobre el DNS embebido de Docker sin fallar al arrancar ni caerse si un backend está detenido.
2. **Descubrimiento del lado del cliente (*Client-Side Discovery*) con Service Registry en Redis:**
   - En lugar de agregar infraestructura extra (Consul o etcd), Enviali reutiliza **`redis:7-alpine`** (`$0`) como **Service Registry dinámico** bajo claves `enviali:registry:<servicio>:<instance_id>` con expiración **TTL de `15s`** y heartbeat asíncrono cada **`5s`**.
   - `central` expone `GET /api/v1/registry` y `GET /api/v1/registry/{service_name}` usando `SCAN` no bloqueante + consulta de `TTL`.
   - En cada `POST /checkout`, `services/ecommerce/app.py` invoca `resolve_central_url(...)` para descubrir en Redis una instancia `"ready"` de `central` (`discovery_source = "redis_registry"`). Si Redis está vacío o caído, degrada determinísticamente a `CENTRAL_API_URL` (`discovery_source = "fallback_config"`) sin interrumpir las compras ni los tests unitarios.

### 5.2 Healthchecks diferenciados: Liveness vs. Readiness (*"registrado ≠ listo"*)

| Sonda | Pregunta que responde | Qué verifica en Enviali | Acción esperada ante falla |
|---|---|---|---|
| **`GET /health/live`** | *¿El proceso HTTP sigue vivo?* | Solo que el loop ASGI responde (`200 OK`, `"status": "alive"`). **No consulta PostgreSQL ni SQLite**, evitando reinicios en cascada si cae la BD. | Reiniciar el contenedor afectado si deja de responder. |
| **`GET /health/ready`** | *¿Puede recibir tráfico real ahora?* | Ejecuta `SELECT 1` y conteo mínimo sobre PostgreSQL (`central`) o SQLite (`ecommerce`). Devuelve `200` (`"status": "ready"`) o `503`. | Sacar la instancia del balanceo / registro. |
| **Heartbeat condicional en Registry** | *¿Una instancia registrada sigue lista?* | Antes de renovar `SET ... EX 15` cada `5s`, el worker valida `_check_db_ready()` / `_check_sqlite_ready()`; si falla la BD, **elimina su propia clave** en Redis. | Evita dirigir clientes hacia nodos recién iniciados o con BD caída. |

Se conserva adicionalmente `GET /health` para retrocompatibilidad completa con los consumidores de M2 y M3 (incluido `portal_web` en Vercel Hobby).

---

## 6. Arquitectura Implementada en M4 (7 Contenedores en `enviali-net`)

### 6.1 Diagrama de arquitectura con API Gateway Nginx y Service Registry

```mermaid
flowchart LR
    USR["Cliente / Portal Web (:8080 / Vercel Hobby)"] -->|HTTP REST| GW["gateway (nginx:1.27-alpine :8090)\nresolver 127.0.0.11 dynamic DNS"]

    GW -->|/api/v1/*, /docs, /openapi.json| CEN["central (FastAPI 0.4.0 :8000)\n/health/live · /health/ready · /api/v1/registry"]
    GW -->|/tienda-1/*| T1["tienda-1 (ecommerce 0.4.0 :8001)\nSQLite tienda1_data + client discovery"]
    GW -->|/tienda-2/*| T2["tienda-2 (ecommerce 0.4.0 :8002)\nSQLite tienda2_data + client discovery"]

    CEN --- PG[("postgres-central\nPostgreSQL 16")]
    CEN -->|Heartbeat 5s / TTL 15s + Pub/Sub| RED[("redis:7-alpine\nenviali:registry:* + enviali:eventos:envios")]
    T1 <-->|Heartbeat 5s + Discovery + Sub| RED
    T2 <-->|Heartbeat 5s + Discovery + Sub| RED
    T1 -->|POST /cotizar y /envios vía URL descubierta| CEN
    USR -.->|GET /partials/registry| GW
```

### 6.2 Secuencia de Registro, Discovery en Checkout y Expiración TTL

```mermaid
sequenceDiagram
    autonumber
    participant C as central (:8000)
    participant T1 as tienda-1 (:8001)
    participant T2 as tienda-2 (:8002)
    participant R as redis (Service Registry)
    participant GW as gateway (Nginx :8090)

    loop Cada 5s si readiness OK (SELECT 1)
        C->>R: SET enviali:registry:central:<id> EX 15 (status=ready)
        T1->>R: SET enviali:registry:tienda-1:<id> EX 15 (status=ready)
        T2->>R: SET enviali:registry:tienda-2:<id> EX 15 (status=ready)
    end

    Note over GW,T1: Checkout con discovery client-side
    GW->>T1: POST /tienda-1/checkout (rewrite -> /checkout)
    T1->>R: SCAN enviali:registry:central:* -> http://central:8000
    T1->>C: POST /api/v1/cotizar + POST /api/v1/envios
    C-->>T1: 201 Created (tracking_code, version=1)
    T1-->>GW: 201 Created (discovery_source="redis_registry")

    Note over T2,R: Caída abrupta sin deregistro ordenado (SIGKILL)
    T2--xR: Proceso terminado -> sin más heartbeats
    Note right of R: A los 15s Redis expira la clave por TTL
    GW->>C: GET /api/v1/registry/tienda-2
    C->>R: SCAN enviali:registry:tienda-2:* -> []
    C-->>GW: 404 Not Found (Sin instancias activas para tienda-2)
```

### 6.3 Inventario de los 7 contenedores y rutas del API Gateway

| Servicio | Imagen / Build | Puerto Host:Contenedor | Rol en M4 | `depends_on` |
|---|---|---|---|---|
| `postgres-central` | `postgres:16-alpine` | Interno `5432` | `tarifas_zona`, `envios`, `historial_estados` | — (`pg_isready`) |
| `redis` | `redis:7-alpine` | Interno `6379` | Pub/Sub (`enviali:eventos:envios`) + Service Registry (`enviali:registry:*`, TTL `15s`) | — (`redis-cli ping`) |
| `central` | `./services/central` | `${CENTRAL_PORT:-8000}:8000` | OpenAPI `0.4.0`, `/health/live`, `/health/ready`, `/api/v1/registry`, cotizar/envíos/409 | `postgres-central` (`service_healthy`) |
| `tienda-1` | `./services/ecommerce` | `${TIENDA1_PORT:-8001}:8000` | SQLite `tienda1_data`, OpenAPI `0.4.0`, `/health/live`, `/health/ready`, heartbeat y discovery `central` | **Ninguna** |
| `tienda-2` | `./services/ecommerce` | `${TIENDA2_PORT:-8002}:8000` | SQLite `tienda2_data`, OpenAPI `0.4.0`, `/health/live`, `/health/ready`, heartbeat y discovery `central` | **Ninguna** |
| `gateway` | `nginx:1.27-alpine` | `${GATEWAY_PORT:-8090}:80` | Proxy inverso en `infra/nginx/nginx.conf` con DNS dinámico (`127.0.0.11`) | **Ninguna** |
| `portal-web` | `./portal_web` | `${PORTAL_PORT:-8080}:8000` | Monitor M2–M4 (`live + ready`, `/partials/registry`, enlaces OpenAPI y checkout/tracking) | **Ninguna** |

---

## 7. Evidencia Real Reproducible en Segunda Máquina (`@gabexe`)

Verificación ejecutada desde cero el **29/11/2026** sobre el equipo de **Guillermo Gabriel Gimenez (`@gabexe`)** tras aprobar y mergear `#40`, `#41` y `#42` en `main` (`6ca27fb`), con **Docker `29.9.2`** y **Docker Compose `5.6.1`**:

### 7.1 Arranque limpio de los 7 contenedores (`docker compose ps`)

```bash
cp .env.example .env
docker compose config --quiet
docker compose down -v && docker compose up --build -d
docker compose ps
```

```text
NAME                         IMAGE                     COMMAND                  SERVICE            CREATED          STATUS                    PORTS
enviali-central-1            enviali-central           "uvicorn app:app --h…"   central            12 seconds ago   Up Less than a second     0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp
enviali-gateway-1            nginx:1.27-alpine         "/docker-entrypoint.…"   gateway            13 seconds ago   Up 10 seconds             0.0.0.0:8090->80/tcp, [::]:8090->80/tcp
enviali-portal-web-1         enviali-portal-web        "uvicorn app:app --h…"   portal-web         13 seconds ago   Up 11 seconds             0.0.0.0:8080->8000/tcp, [::]:8080->8000/tcp
enviali-postgres-central-1   postgres:16-alpine        "docker-entrypoint.s…"   postgres-central   13 seconds ago   Up 11 seconds (healthy)   5432/tcp
enviali-redis-1              redis:7-alpine            "docker-entrypoint.s…"   redis              13 seconds ago   Up 10 seconds (healthy)   6379/tcp
enviali-tienda-1-1           enviali-ecommerce:local   "uvicorn app:app --h…"   tienda-1           13 seconds ago   Up 10 seconds             0.0.0.0:8001->8000/tcp, [::]:8001->8000/tcp
enviali-tienda-2-1           enviali-ecommerce:local   "uvicorn app:app --h…"   tienda-2           13 seconds ago   Up 9 seconds              0.0.0.0:8002->8000/tcp, [::]:8002->8000/tcp
```

### 7.2 Suites `pytest` completas (`27 passed`) y paridad OpenAPI

```bash
docker compose exec -T central python -m pytest -v
# tests/test_central.py::test_health_and_seed_idempotency PASSED                    [ 10%]
# tests/test_central.py::test_info_endpoint PASSED                                  [ 20%]
# tests/test_central.py::test_health_returns_503_when_db_fails PASSED               [ 30%]
# tests/test_central.py::test_cotizacion_volumetrica_y_peso_real PASSED             [ 40%]
# tests/test_central.py::test_crear_envio_publica_evento_y_transiciona PASSED       [ 50%]
# tests/test_concurrencia.py::test_doble_actualizacion_concurrente_resuelta_con_409 PASSED [ 60%]
# tests/test_concurrencia.py::test_reintento_tras_releer_version_actualizada PASSED [ 70%]
# tests/test_contratos_registry.py::test_health_live_and_ready_separation PASSED    [ 80%]
# tests/test_contratos_registry.py::test_registry_list_discovery_and_503_on_redis_failure PASSED [ 90%]
# tests/test_contratos_registry.py::test_openapi_contract_and_strict_422_validation PASSED [100%]
# ======================== 10 passed, 1 warning in 2.79s =========================

docker compose exec -T tienda-1 python -m pytest -v
# tests/test_contratos_discovery.py::test_health_live_and_ready_separation PASSED   [ 11%]
# tests/test_contratos_discovery.py::test_resolve_central_url_and_fallback PASSED   [ 22%]
# tests/test_contratos_discovery.py::test_checkout_uses_discovered_central_url PASSED [ 33%]
# tests/test_contratos_discovery.py::test_openapi_contract_and_422_validation PASSED [ 44%]
# tests/test_ecommerce.py::test_isolated_sqlite_per_store_and_idempotent_seed PASSED [ 55%]
# tests/test_ecommerce.py::test_info_endpoint PASSED                                [ 66%]
# tests/test_ecommerce.py::test_health_returns_503_when_db_fails PASSED             [ 77%]
# tests/test_ecommerce.py::test_checkout_sincrono_persiste_orden_y_replica_y_falla_503_si_cae_central PASSED [ 88%]
# tests/test_ecommerce.py::test_apply_tracking_event_idempotencia_y_orden_causal PASSED [100%]
# ========================= 9 passed, 1 warning in 1.90s =========================

docker compose exec -T portal-web python -m pytest -v
# tests/test_portal.py::test_portal_health PASSED                                   [ 12%]
# tests/test_portal.py::test_index_muestra_todos_los_nodos_up PASSED                [ 25%]
# tests/test_portal.py::test_degradacion_limpia_cuando_central_esta_caido PASSED    [ 37%]
# tests/test_portal.py::test_checkout_exitoso_via_portal PASSED                     [ 50%]
# tests/test_portal.py::test_probar_concurrencia_muestra_200_y_409 PASSED           [ 62%]
# tests/test_portal.py::test_tracking_mantiene_replica_sqlite_cuando_central_cae PASSED [ 75%]
# tests/test_portal.py::test_partials_registry_muestra_instancias_y_degrada_en_200 PASSED [ 87%]
# tests/test_portal.py::test_partials_registry_usa_gateway_url_cuando_esta_configurada PASSED [100%]
# ========================= 8 passed, 1 warning in 0.33s =========================
```

- **Gateway y contratos OpenAPI en vivo:** `GET :8090/gateway/health` → `HTTP 200` (`{"status":"ok","service":"nginx-gateway","version":"0.4.0"}`); `GET :8090/docs`, `/openapi.json`, `/tienda-1/openapi.json` y `/tienda-2/openapi.json` → `HTTP 200`; comparación exacta con [`contracts/central-openapi.json`](../../contracts/central-openapi.json) y [`contracts/ecommerce-openapi.json`](../../contracts/ecommerce-openapi.json) (`OPENAPI_PARITY_OK: 10 central paths, 9 ecommerce paths`).
- **Liveness vs. Readiness:** `GET :8000/health/live` (`{"status":"alive","service":"central","hostname":"bd12b2bca428"}`) y `GET :8000/health/ready` (`{"status":"ready",...,"tarifas_count":3}`); análogo en `tienda-1` (`hostname: "2d6ca8e956bb"`, `productos_count: 2`).

### 7.3 Ciclo de vida real del Service Registry, Discovery, Concurrencia y Autonomía

1. **Registro inicial (`3/3` instancias):** `GET http://localhost:8090/api/v1/registry` devolvió `total: 3` (`central` `ttl_seconds: 13`, `tienda-1` `ttl_seconds: 13`, `tienda-2` `ttl_seconds: 14`, todos `status: "ready"`).
2. **Deregistro limpio (`docker compose stop tienda-2`):** al ejecutar el apagado ordenado (`SIGTERM` + cleanup en `lifespan`), `GET :8090/api/v1/registry/tienda-2` devolvió de inmediato **`HTTP 404`** (`{"detail":"Sin instancias activas para tienda-2"}`) y `total` bajó a `2`; al hacer `docker compose start tienda-2`, volvió a `total: 3`.
3. **Expiración automática por TTL ante caída abrupta (`docker compose kill -s SIGKILL tienda-2`):**
   - Justo tras matar el proceso sin cleanup (`SIGKILL`), `GET :8090/api/v1/registry/tienda-2` seguía devolviendo la instancia con **`ttl_seconds: 10`**.
   - Luego de esperar el vencimiento de TTL (>15s), `GET :8090/api/v1/registry/tienda-2` devolvió automáticamente **`HTTP 404`** (`{"detail":"Sin instancias activas para tienda-2"}`), sin reiniciar `redis`, `gateway` ni `central`; tras `docker compose start tienda-2`, volvió a `total: 3`.
4. **Checkout con Discovery client-side + Concurrencia + Pub/Sub vía Gateway:**
   - `POST http://localhost:8090/tienda-1/checkout` (`IND-REM-001`, zona `2`) → **`HTTP 201`**, `tracking_code: "ENV-A7BB0948"`, **`discovery_source: "redis_registry"`**, `costo_envio: 5125.0`.
   - `POST http://localhost:8080/acciones/probar-concurrencia` (`version_esperada=1`) → `TIENDA: 200 OK` (`DESPACHADO_TIENDA`, `v=2`) + `CHOFER: 409 Conflict` (`version_conflict`).
   - `GET :8090/tienda-1/replica/tracking/ENV-A7BB0948` → `HTTP 200` (`DESPACHADO_TIENDA`, `version_central: 2`); `GET :8090/tienda-2/replica/tracking/ENV-A7BB0948` → **`HTTP 404`**.
5. **Autonomía ante caída de Central (`docker compose stop central`):**
   - `GET :8090/gateway/health` → `HTTP 200`; `GET :8090/tienda-1/health` → `HTTP 200` (`replicas_count: 1`); `GET :8090/tienda-1/replica/tracking/ENV-A7BB0948` → `HTTP 200`.
   - `GET :8090/api/v1/registry` devolvió `HTTP 504 Gateway Time-out` desde Nginx sin tumbar el proxy; `GET :8080/partials/registry` degradó en **`HTTP 200`** (`Service Registry no disponible (HTTP 503)` / `Degradado · ReadTimeout`).
   - Tras `docker compose start central`, `GET :8090/api/v1/registry` recuperó `total: 3` (`central`, `tienda-1`, `tienda-2`).
6. **Portal público en Vercel Hobby (observado el 29/11/2026 tras el merge de `#42`):** `https://enviali.vercel.app/` y `/health` respondieron **`HTTP 200 OK`** (`hostname: "169.254.70.37"`), mientras `/partials/registry` devolvió `HTTP 404` durante la corrida a la espera de que el proyecto en Vercel dispare el rebuild de `portal_web` desde `main`.

---

## 8. Trazabilidad GitHub Flow y Alcance Incremental

- **PRs técnicos implementados por `@MateoG-2004` y revisados/mergeados en `main` por `@gabexe`:**
  - Issue `#35` → [`PR #40`](https://github.com/MateoG-2004/enviali/pull/40): Nginx API Gateway (`gateway` en `:8090`), Service Registry Redis con TTL, `/health/live` vs. `/health/ready` y OpenAPI `0.4.0` en `central` (`contracts/central-openapi.json`).
  - Issue `#36` → [`PR #41`](https://github.com/MateoG-2004/enviali/pull/41): OpenAPI `0.4.0` (`contracts/ecommerce-openapi.json`), `/health/live` vs. `/health/ready`, heartbeat y discovery client-side con fallback en `ecommerce`.
  - Issue `#37` → [`PR #42`](https://github.com/MateoG-2004/enviali/pull/42): Panel `/partials/registry`, sondas `live + ready` y enlaces OpenAPI en `portal_web`.
- **Documentación y cierre de Entrega 4 (`@gabexe`):**
  - Issue `#38` (`feature/m4-informe-y-readme`): este informe y actualización de [`README.md`](../../README.md).
  - Issue `#39` (`feature/m4-certificacion-e4`): auditoría final `4/4` de `TP 04`, `docs/entrega-4/certificacion-entrega-4.md` y publicación del release oficial **`v4-middleware`**.
- **Alcance incremental M5–M6:** **JWT por roles + validación OTP/PIN + TLS autofirmado en Nginx** corresponden al **Módulo 5 (`v5-seguridad`)**; **Circuit Breaker (`pybreaker`) + Retry/Caché Redis + escalado `--scale central=3` + Locust** corresponden al **Módulo 6 (`v6-final`)**.

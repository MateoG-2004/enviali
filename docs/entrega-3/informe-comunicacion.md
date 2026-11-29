# Entrega 3 — Informe de Comunicación y Sincronización (Módulo 3)

**Proyecto:** Enviali — Plataforma Distribuida de Logística y Tracking de Envíos  
**Asignatura:** Programación Distribuida y Componentes · Grupo N° 10 · Temática #9 (*Logística y tracking de envíos*)  
**Vista de Kruchten profundizada:** Vista de Procesos (*Comunicación, Semántica de Entrega, Causalidad y Concurrencia*)  

---

## 1. Datos Generales y Objetivo de Entrega 3

| Campo | Detalle |
|---|---|
| **Integrantes y rol en Sprint 3 (M3)** | **Guillermo Gabriel Gimenez** (`@gabexe`, Leg. `179794`) — Lead Developer M3 · **Mateo Agustin Gomes** (`@MateoG-2004`, Leg. `177320`) — Reviewer / QA M3 |
| **Tag / Release objetivo** | `v3-comunicacion` (sobre rama protegida `main`) |
| **Fecha de entrega** | 29/11/2026 |
| **Repositorio GitHub** | https://github.com/MateoG-2004/enviali |
| **Portal Web Público (\$0 · Vercel Hobby)** | https://enviali.vercel.app (`Root Directory = portal_web`) |
| **Tablero Scrum (GitHub Projects)** | https://github.com/users/MateoG-2004/projects/1 |
| **Releases previos certificados** | [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) · [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) · [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura) |

El objetivo de la **Entrega 3** es incorporar sobre la infraestructura multi-nodo de M2 un **canal de comunicación síncrono**, un **canal de comunicación asíncrono** y la **resolución demostrable de un caso concreto de concurrencia** ante escrituras simultáneas sobre el mismo recurso, fundamentando explícitamente por qué corresponde cada semántica en cada punto del sistema.

---

## 2. Modos de Comunicación (`Modulo-3-Comunicacion` · Tema 1)

De acuerdo con el marco conceptual del **Módulo 3**, las interacciones entre procesos distribuidos se clasifican en tres modos principales:

| Modo | Comportamiento temporal | Ventajas y costos | Uso en Enviali (M3) |
|---|---|---|---|
| **Síncrono** | El emisor envía la solicitud y queda esperando la respuesta (`HTTP 200`/`201`/`409`/`503`) antes de continuar. | Flujo lineal fácil de razonar; acumula latencia y acopla disponibilidad durante la petición. | **REST HTTP (`FastAPI` + `httpx`)** en cotización, checkout/alta de envío y actualización de estado. |
| **Asíncrono** | El emisor publica el evento y continúa sin esperar confirmación de cada suscriptor. | Desacopla temporalmente a emisor y receptores; evita cascadas de bloqueo si una tienda está lenta o caída. | **Redis Pub/Sub** (`redis:7-alpine`, canal `enviali:eventos:envios`) hacia réplicas SQLite de tiendas. |
| **Orientado a flujo** | Transmisión continua sin mensajes discretos delimitados (ej. telemetría IoT o streaming multimedia). | Baja latencia para flujos continuos, innecesario para transiciones discretas de negocio. | **No aplica en M3:** las órdenes y cambios de estado son eventos discretos auditables. |

### 2.1 Justificación puntual de cada semántica en Enviali

1. **Canal Síncrono (REST HTTP) en Cotización, Checkout y Transiciones de Estado:**
   - **`POST /api/v1/cotizar` y `POST /api/v1/envios` (`central`) consumidos por `POST /checkout` (`tienda-1` / `tienda-2`):** al momento en que un comprador confirma la compra, el e-commerce necesita conocer de inmediato el costo calculado por Central (comparando `peso_real_kg` contra `peso_volumetrico_kg = (L × A × H) / 5000` y aplicando la tarifa de zona) y obtener el `tracking_code` asignado antes de grabar `OrdenLocal` como `CONFIRMADA`. Si Central no responde, el checkout falla explícitamente con `HTTP 503` sin dejar órdenes huérfanas sin envío.
   - **`PATCH /api/v1/envios/{tracking_code}/estado` (`central`):** un operador o chofer necesita confirmación inmediata de si su transición de estado (`CREADO → DESPACHADO_TIENDA → EN_TRANSITO → ENTREGADO`) fue aceptada (`200 OK`) o rechazada por conflicto de versión (`409 Conflict`).
2. **Canal Asíncrono (Redis Pub/Sub) en Difusión de Tracking hacia Réplicas Locales:**
   - Cada vez que `central` crea un envío (`201`) o concreta una transición (`200`), publica un evento JSON en el canal **`enviali:eventos:envios`** de Redis.
   - Los workers en segundo plano (`redis.asyncio`) de `tienda-1` y `tienda-2` reciben esos eventos y actualizan su tabla local **`tracking_replicas`** en SQLite.
   - **Por qué es asíncrono y tolerante a fallos:** si `central` hiciera `POST` síncronos contra todas las tiendas dentro de la transacción de escritura, la caída o lentitud de una tienda bloquearía las operaciones de logística global. Con Redis Pub/Sub, `central` permanece desacoplado e incluso sigue operando si Redis cae (`evento_publicado: false`), y las tiendas siguen sirviendo `GET /replica/tracking/{tracking_code}` desde SQLite aun cuando `central` esté detenido.

---

## 3. Semánticas de Entrega e Idempotencia (`Modulo-3-Comunicacion` · Tema 2)

En redes reales sujetas a fallos parciales, las garantías de entrega de mensajes se agrupan en tres niveles:

| Semántica | Definición | Riesgo principal | Relación con Enviali (M3) |
|---|---|---|---|
| **Como máximo una vez** (*at-most-once*) | Se envía una sola vez, sin reintentos; ante fallo de enlace el mensaje se pierde. | Pérdida de notificaciones si el suscriptor está desconectado o el broker no retiene mensajes. | Comportamiento nativo del transporte **Redis Pub/Sub** puro (fire-and-forget sin persistencia de cola). |
| **Al menos una vez** (*at-least-once*) | El emisor reintenta hasta confirmar recepción; garantiza no perder mensajes pero puede duplicarlos. | Duplicación de efectos si el receptor ejecuta acciones no idempotentes. | Requiere consumidores idempotentes ante reintentos o redespachos. |
| **Efectivamente una vez** (*effectively-once*) | Combinación práctica de entrega/reintento más **deduplicación e idempotencia en el receptor**. | Exige estado de control (`event_id` / `version`) en el lado receptor. | Implementado en `apply_tracking_event` de `services/ecommerce/app.py`. |

### 3.1 Cómo se garantiza comportamiento idempotente y seguro en las réplicas SQLite

Tal como enfatiza el material de cátedra (*"la garantía real vive en la lógica de la aplicación, no en magia de red"*), cada evento publicado por `central` incluye `event_id` (UUID v4), `tienda_id`, `tracking_code`, `estado`, `ultima_ubicacion`, `timestamp` y `version` entera incremental. Al recibir un mensaje en `services/ecommerce/app.py`, `apply_tracking_event` aplica tres reglas:

1. **Aislamiento de dominio por tienda:** si `event["tienda_id"] != STORE_ID`, el evento se descarta (`tienda-2` nunca almacena envíos de `tienda-1`).
2. **Guardia causal e idempotente (`incoming_version <= replica.version_central`):** si la réplica SQLite ya tiene una versión igual o superior, el mensaje repetido o atrasado se ignora sin sobrescribir ni duplicar registros.
3. **Bootstrap local en checkout:** al confirmar `POST /checkout`, la tienda persiste también la `TrackingReplica` inicial (`version_central = 1`) en la misma transacción local que `OrdenLocal`, evitando depender del timing de suscripción inicial del worker ante la primera creación.

---

## 4. Relojes Lógicos y Causalidad (`Modulo-3-Comunicacion` · Tema 3)

Sin un reloj físico global perfectamente sincronizado entre contenedores o nodos remotos, los timestamps locales (`updated_at` o `sincronizado_at`) no bastan por sí solos para determinar qué evento ocurrió antes o descartar un mensaje viejo que llega fuera de orden.

- **Reloj lógico de Lamport vs. Reloj vectorial:** un **reloj lógico monótono** asigna un contador entero creciente que preserva la relación causal (*si A causó B, entonces C(A) < C(B)*), mientras que un **reloj vectorial** mantiene un vector de contadores por proceso para distinguir causalidad de concurrencia pura.
- **Aplicación en Enviali (`version` en PostgreSQL → `version_central` en SQLite):**
  - El Nodo Central actúa como autoridad causal por cada agregado `Envio` en PostgreSQL: el envío nace con `version = 1` (`CREADO`) y cada transición válida incrementa `version` atómicamente (`1 → 2 → 3 → 4`).
  - Ese entero monótono viaja en cada evento Pub/Sub hacia las tiendas, donde `TrackingReplica` lo compara contra `version_central`. Así, si un evento de `version = 2` llegara después de `version = 3`, la condición `incoming_version <= replica.version_central` impide cualquier regresión de estado sin depender de la sincronización horaria de los nodos.

---

## 5. Coordinación, Exclusión Mutua y Control de Concurrencia (`Modulo-3-Comunicacion` · Tema 4)

### 5.1 Caso de concurrencia concreto identificado

Dos actores distintos (por ejemplo, el operador de **`TIENDA`** que confirma el despacho y un **`CHOFER`** que escanea el paquete en plataforma de carga) consultan un mismo envío en estado `CREADO` con **`version = 1`** e intentan ejecutar simultáneamente `PATCH /api/v1/envios/{tracking_code}/estado` hacia `DESPACHADO_TIENDA` enviando ambos `version_esperada = 1`. Sin control de concurrencia, la segunda escritura sobreescribiría ciegamente a la primera (*lost update*) y duplicaría la bitácora y eventos Pub/Sub.

### 5.2 Resolución implementada: Control Optimista por Versión (`HTTP 409 Conflict`)

Se adoptó **Control Optimista de Concurrencia (OCC)** mediante una columna `version` en la tabla `envios` de PostgreSQL y una sentencia SQL condicional atómica en `services/central/app.py`:

```sql
UPDATE envios
SET estado = :nuevo_estado,
    version = version + 1,
    ultima_ubicacion = :nueva_ubicacion,
    updated_at = :ahora
WHERE tracking_code = :tracking_code
  AND version = :version_esperada;
```

1. **Comparación frente a bloqueo pesimista (`SELECT ... FOR UPDATE` prolongado):** el bloqueo optimista evita retener locks entre peticiones HTTP independientes (donde el usuario o servicio leyó el recurso previamente en otro request) y permite detectar conflictos reales en el instante del commit mediante `result.rowcount == 0`.
2. **Comportamiento determinista ante colisión:**
   - La primera transacción que ejecuta el `UPDATE` encuentra `version = 1`, actualiza a `version = 2`, registra el `HistorialEstado`, publica en Redis Pub/Sub y responde **`200 OK`**.
   - La segunda transacción concurrente falla la verificación de versión (ya sea en la lectura previa o por `rowcount == 0` si compitió en el mismo instante en PostgreSQL) y responde **`409 Conflict`** con el detalle estructurado `"error": "version_conflict"`, `version_esperada: 1`, `version_actual: 2` y `estado_actual: "DESPACHADO_TIENDA"`.
   - El cliente perdedor puede reintentar limpiamente releyendo la versión actual (`version = 2`) para la siguiente transición válida (`EN_TRANSITO`), comportamiento verificado en `services/central/tests/test_concurrencia.py`.

---

## 6. Arquitectura Implementada en M3 y Contratos

### 6.1 Diagrama de flujo síncrono y asíncrono (Checkout + Redis Pub/Sub)

```mermaid
flowchart LR
    USR["Usuario / Portal Web (:8080 / Vercel)"] -->|POST /acciones/checkout| PW["portal-web (FastAPI + HTMX)"]
    PW -->|POST /checkout| T1["tienda-1 (SQLite tienda1_data)"]
    T1 -->|1. POST /api/v1/cotizar (Síncrono)| CEN["central (FastAPI)"]
    T1 -->|2. POST /api/v1/envios (Síncrono)| CEN
    CEN -->|INSERT envios v=1 + historial| PG[("postgres-central (PostgreSQL 16)")]
    CEN -.->|3. PUBLISH enviali:eventos:envios| RED[("redis:7-alpine (Pub/Sub)")]
    RED -.->|4. Worker redis.asyncio (tienda_id==tienda-1)| T1
    RED -.->|Descarta evento ajeno (tienda_id!=tienda-2)| T2["tienda-2 (SQLite tienda2_data)"]
```

### 6.2 Diagrama de secuencia de colisión concurrente (`200 OK` vs. `409 Conflict`)

```mermaid
sequenceDiagram
    autonumber
    participant T as Actor TIENDA
    participant C as Actor CHOFER
    participant API as central (FastAPI)
    participant DB as postgres-central
    participant R as redis (Pub/Sub)
    participant T1 as tienda-1 (SQLite)

    Note over T,C: Ambos leyeron ENV-... en estado CREADO (version=1)
    par Escrituras simultáneas
        T->>API: PATCH /estado {nuevo_estado: DESPACHADO_TIENDA, version_esperada: 1}
        C->>API: PATCH /estado {nuevo_estado: DESPACHADO_TIENDA, version_esperada: 1}
    end
    API->>DB: UPDATE envios SET version=version+1 WHERE tracking_code=... AND version=1
    DB-->>API: rowcount=1 (TIENDA gana, version=2)
    API->>R: PUBLISH enviali:eventos:envios (version=2)
    API-->>T: 200 OK (estado=DESPACHADO_TIENDA, version=2)
    API->>DB: UPDATE envios ... WHERE version=1 (para CHOFER)
    DB-->>API: rowcount=0 (versión ya avanzó a 2)
    API-->>C: 409 Conflict (error=version_conflict, version_actual=2)
    R-->>T1: Evento version=2 -> incoming_version > 1 -> actualiza SQLite
```

### 6.3 Inventario de los 6 contenedores y contratos en `docker-compose.yml`

| Servicio | Imagen / Build | Puerto Host:Contenedor | Rol en M3 y persistencia | `depends_on` |
|---|---|---|---|---|
| `postgres-central` | `postgres:16-alpine` | Interno `5432` | Tablas `tarifas_zona`, `envios` (`version`, `otp_hash`), `historial_estados` | — (`pg_isready`) |
| `redis` | `redis:7-alpine` | Interno `6379` | Broker Pub/Sub canal `enviali:eventos:envios` | — (`redis-cli ping`) |
| `central` | `./services/central` | `${CENTRAL_PORT:-8000}:8000` | REST síncrono (`/api/v1/cotizar`, `/api/v1/envios`, `/estado` con `409`), publicador Pub/Sub | `postgres-central` (`service_healthy`) |
| `tienda-1` | `./services/ecommerce` | `${TIENDA1_PORT:-8001}:8000` | SQLite `tienda1_data` (`productos`, `ordenes_locales`, `tracking_replicas`) + worker `redis.asyncio` | **Ninguna** (autónomo) |
| `tienda-2` | `./services/ecommerce` | `${TIENDA2_PORT:-8002}:8000` | SQLite `tienda2_data` (`productos`, `ordenes_locales`, `tracking_replicas`) + worker `redis.asyncio` | **Ninguna** (autónomo) |
| `portal-web` | `./portal_web` | `${PORTAL_PORT:-8080}:8000` | Monitor M2 + flujo interactivo M3 (`/acciones/checkout`, `/acciones/avanzar-estado`, `/acciones/probar-concurrencia`, `/partials/tracking`) | **Ninguna** (Vercel Hobby ready) |

---

## 7. Evidencia Real Reproducible en Segunda Máquina (`@MateoG-2004`)

Todas las pruebas fueron ejecutadas desde cero el **29/11/2026** en el equipo de Mateo Agustin Gomes (`@MateoG-2004`) tras mergear `#30`, `#31` y `#32` en `main` (`bb5e127`), con **Docker `29.1.3`** y **Docker Compose `2.40.3`** (configurando `PORTAL_PORT=8081` en `.env` por puerto `8080` ocupado localmente en dicho equipo).

### 7.1 Arranque desde cero de los 6 contenedores (`docker compose ps`)

```bash
cp .env.example .env
docker compose down -v && docker compose up --build -d
docker compose ps
```

```text
NAME                         IMAGE                     COMMAND                  SERVICE            CREATED          STATUS                    PORTS
enviali-central-1            enviali-central           "uvicorn app:app --h…"   central            20 seconds ago   Up 15 seconds             0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp
enviali-portal-web-1         enviali-portal-web        "uvicorn app:app --h…"   portal-web         21 seconds ago   Up 20 seconds             0.0.0.0:8081->8000/tcp, [::]:8081->8000/tcp
enviali-postgres-central-1   postgres:16-alpine        "docker-entrypoint.s…"   postgres-central   21 seconds ago   Up 20 seconds (healthy)   5432/tcp
enviali-redis-1              redis:7-alpine            "docker-entrypoint.s…"   redis              21 seconds ago   Up 20 seconds (healthy)   6379/tcp
enviali-tienda-1-1           enviali-ecommerce:local   "uvicorn app:app --h…"   tienda-1           21 seconds ago   Up 20 seconds             0.0.0.0:8001->8000/tcp, [::]:8001->8000/tcp
enviali-tienda-2-1           enviali-ecommerce:local   "uvicorn app:app --h…"   tienda-2           21 seconds ago   Up 20 seconds             0.0.0.0:8002->8000/tcp, [::]:8002->8000/tcp
```

### 7.2 Suites de pruebas automatizadas (`18 passed` + concurrencia aislada)

```bash
docker compose exec -T central python -m pytest -v
# tests/test_central.py::test_health_and_seed_idempotency PASSED           [ 14%]
# tests/test_central.py::test_info_endpoint PASSED                         [ 28%]
# tests/test_central.py::test_health_returns_503_when_db_fails PASSED      [ 42%]
# tests/test_central.py::test_cotizacion_volumetrica_y_peso_real PASSED    [ 57%]
# tests/test_central.py::test_crear_envio_publica_evento_y_transiciona PASSED [ 71%]
# tests/test_concurrencia.py::test_doble_actualizacion_concurrente_resuelta_con_409 PASSED [ 85%]
# tests/test_concurrencia.py::test_reintento_tras_releer_version_actualizada PASSED [100%]
# ========================= 7 passed, 1 warning in 0.99s =========================

docker compose exec -T central python -m pytest -v -s tests/test_concurrencia.py
# tests/test_concurrencia.py::test_doble_actualizacion_concurrente_resuelta_con_409 PASSED
# tests/test_concurrencia.py::test_reintento_tras_releer_version_actualizada PASSED
# ========================= 2 passed, 1 warning in 0.69s =========================

docker compose exec -T tienda-1 python -m pytest -v
# tests/test_ecommerce.py::test_isolated_sqlite_per_store_and_idempotent_seed PASSED [ 20%]
# tests/test_ecommerce.py::test_info_endpoint PASSED                       [ 40%]
# tests/test_ecommerce.py::test_health_returns_503_when_db_fails PASSED    [ 60%]
# tests/test_ecommerce.py::test_checkout_sincrono_persiste_orden_y_replica_y_falla_503_si_cae_central PASSED [ 80%]
# tests/test_ecommerce.py::test_apply_tracking_event_idempotencia_y_orden_causal PASSED [100%]
# ========================= 5 passed, 1 warning in 0.87s =========================

docker compose exec -T portal-web python -m pytest -v
# tests/test_portal.py::test_portal_health PASSED                          [ 16%]
# tests/test_portal.py::test_index_muestra_todos_los_nodos_up PASSED       [ 33%]
# tests/test_portal.py::test_degradacion_limpia_cuando_central_esta_caido PASSED [ 50%]
# tests/test_portal.py::test_checkout_exitoso_via_portal PASSED            [ 66%]
# tests/test_portal.py::test_probar_concurrencia_muestra_200_y_409 PASSED  [ 83%]
# tests/test_portal.py::test_tracking_mantiene_replica_sqlite_cuando_central_cae PASSED [100%]
# ========================= 6 passed, 1 warning in 0.35s =========================
```

### 7.3 Prueba E2E en vivo: Checkout síncrono, colisión `409`, sincronización Pub/Sub y resiliencia

1. **Checkout síncrono en `tienda-1` (`POST http://localhost:8001/checkout`):**
   ```json
   {
     "orden_id": 1,
     "orden_externa_id": "tienda-1-A2A69FDC",
     "store_id": "tienda-1",
     "tracking_code": "ENV-0A1B292E",
     "otp_pin": "5411",
     "estado": "CREADO",
     "version": 1,
     "total_productos": 37000.0,
     "costo_envio": 5875.0,
     "total_general": 42875.0,
     "cotizacion": {
       "zona_codigo": 2,
       "nombre_zona": "Interior / Gran Córdoba",
       "peso_real_kg": 0.7,
       "peso_volumetrico_kg": 1.2,
       "peso_facturable_kg": 1.2,
       "costo_total": 5875.0
     }
   }
   ```
2. **Colisión concurrente disparada vía portal (`POST /acciones/probar-concurrencia` con `version_esperada=1`):**
   - Actor **`TIENDA`** → **`200 OK`**: `Actualizado a DESPACHADO_TIENDA (nueva versión: 2)`
   - Actor **`CHOFER`** → **`409 Conflict`**: `{'error': 'version_conflict', 'message': 'Conflicto de concurrencia: el envío fue modificado por otra operación', 'tracking_code': 'ENV-0A1B292E', 'version_esperada': 1, 'version_actual': 2, 'estado_actual': 'DESPACHADO_TIENDA'}`
3. **Sincronización automática vía Redis Pub/Sub e aislamiento entre tiendas:**
   - `GET http://localhost:8000/api/v1/envios/ENV-0A1B292E` → `HTTP 200`, `estado: "DESPACHADO_TIENDA"`, `version: 2`.
   - `GET http://localhost:8001/replica/tracking/ENV-0A1B292E` → `HTTP 200`, `source: "sqlite_replica"`, `estado_actual: "DESPACHADO_TIENDA"`, `version_central: 2`, `ultimo_event_id: "6cdc23a7-1111-4f25-8c7c-bcbd26d46f9d"`.
   - `GET http://localhost:8002/replica/tracking/ENV-0A1B292E` → **`HTTP 404`** (`"Tracking no encontrado en réplica local"`), probando el filtrado por `tienda_id` y el aislamiento SQLite.
4. **Resiliencia ante caída de Central (`docker compose stop central`):**
   - `GET http://localhost:8000/health` → `Connection refused` (Central detenido).
   - `GET http://localhost:8001/replica/tracking/ENV-0A1B292E` → **`HTTP 200`** con `estado_actual: "DESPACHADO_TIENDA"` y `version_central: 2`.
   - `GET /partials/tracking?tracking_code=ENV-0A1B292E&store_id=tienda-1` en el portal → **`HTTP 200`** mostrando Central `DOWN / No disponible (503)` y la réplica SQLite local operativa.
   - Tras `docker compose start central` → `GET http://localhost:8000/health` recuperó `HTTP 200` (`envios_count: 1`).

---

## 8. Trazabilidad GitHub Flow y Alcance Incremental

- **PRs técnicos implementados por `@gabexe` y revisados/mergeados en `main` por `@MateoG-2004`:**
  - Issue `#25` → [`PR #30`](https://github.com/MateoG-2004/enviali/pull/30): Redis en Compose, API REST síncrona, publicador Pub/Sub y control optimista `409` en `central`.
  - Issue `#26` → [`PR #31`](https://github.com/MateoG-2004/enviali/pull/31): Checkout REST síncrono, tablas SQLite locales y worker `redis.asyncio` idempotente en `ecommerce`.
  - Issue `#27` → [`PR #32`](https://github.com/MateoG-2004/enviali/pull/32): Flujo interactivo M3 en `portal_web` manteniendo compatibilidad con **Vercel Hobby**.
- **Documentación y cierre de Entrega 3 (`@MateoG-2004`):**
  - Issue `#28` (`feature/m3-informe-y-readme`): este informe y actualización de [`README.md`](../../README.md).
  - Issue `#29` (`feature/m3-certificacion-e3`): auditoría final QA, `docs/entrega-3/certificacion-entrega-3.md` y publicación del release oficial **`v3-comunicacion`**.
- **Alcance incremental M4–M6:** el API Gateway y Service Registry en **Nginx + Redis TTL** corresponden al **Módulo 4 (`v4-middleware`)**; la autenticación **JWT + OTP + HTTPS/TLS** al **Módulo 5 (`v5-seguridad`)**; y **Circuit Breaker + Retry + escalado horizontal + Locust** al **Módulo 6 (`v6-final`)**.

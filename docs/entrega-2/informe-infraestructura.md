# Entrega 2 — Informe de Arquitectura de Infraestructura (Módulo 2)

**Proyecto:** Enviali — Plataforma Distribuida de Logística y Tracking de Envíos  
**Asignatura:** Programación Distribuida y Componentes · Grupo N° 10 · Temática #9 (*Logística y tracking de envíos*)  
**Vista de Kruchten profundizada:** Vista Física (*Arquitectura de Infraestructura*)  

---

## 1. Datos Generales y Objetivo de Entrega 2

| Campo | Detalle |
|---|---|
| **Integrantes y rol en Sprint 2 (M2)** | **Mateo Agustin Gomes** (`@MateoG-2004`, Leg. `177320`) — Lead Developer M2 · **Guillermo Gabriel Gimenez** (`@gabexe`, Leg. `179794`) — Reviewer / QA M2 |
| **Tag / Release objetivo** | `v2-infraestructura` (sobre rama protegida `main`) |
| **Fecha de entrega** | 28/11/2026 |
| **Repositorio GitHub** | https://github.com/MateoG-2004/enviali |
| **Portal Web Público (\$0 · Vercel Hobby)** | https://enviali.vercel.app (`Root Directory = portal_web`) |
| **Tablero Scrum (GitHub Projects)** | https://github.com/users/MateoG-2004/projects/1 |
| **Releases previos certificados** | [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) (Entrega 0) · [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) (Entrega 1) |

El objetivo de la **Entrega 2** es materializar un **esqueleto ejecutable real con nodos físicamente separados** en contenedores Docker independientes (y no una maqueta visual ni interfaces sin backend), verificando que cada nodo pueda iniciarse y detenerse de forma autónoma sobre una red dedicada (`enviali-net`) y fundamentando formalmente la categoría de infraestructura y el modelo de ejecución elegidos.

---

## 2. Clasificación Formal de Infraestructura (`Modulo-2-Arquitectura-de-infraestructura`)

De acuerdo con el marco conceptual de la cátedra (`PDC-Temario-General` y `Módulo 2 — Arquitectura de Infraestructura`), toda aplicación se analiza según **dos ejes ortogonales**:
1. **Arquitectura de desarrollo:** cómo se estructura el código en módulos, capas, interfaces y contratos (profundizado en Módulo 4).
2. **Arquitectura de infraestructura (Vista Física del modelo 4+1 de Kruchten):** cuántas máquinas o nodos existen y cómo se vinculan físicamente entre sí, independientemente del tamaño del código. En esta materia, un **nodo** es cualquier entidad de cómputo independiente —máquina física, máquina virtual, contenedor o proceso— que participa en la comunicación y puede fallar de forma autónoma.

### 2.1 Categoría de infraestructura: Centralizado vs. Paralelo vs. Distribuido

| Categoría | Definición física | Relación de memoria y fallos | Aplicabilidad a Enviali |
|---|---|---|---|
| **Centralizado** | Un único nodo concentra procesamiento y almacenamiento (ej. servidor POS/ERP de un local único con cajas tontas). | Memoria compartida en un único equipo; cualquier caída detiene toda la operación (**SPOF total**). | **Descartado:** si el nodo central de Enviali falla, todas las tiendas e-commerce quedarían paralizadas y sin tracking. |
| **Paralelo** | Múltiples núcleos o procesadores trabajan simultáneamente sobre el mismo problema compartiendo memoria o una interconexión ultrarrápida (ej. GPU, clúster HPC). | Memoria compartida; si el hardware falla cae el procesamiento completo (**no existen fallos parciales independientes**). | **Descartado:** Enviali no resuelve cálculo numérico intensivo en memoria compartida, sino coordinación entre tiendas, depósito y portal web. |
| **Distribuido *(Elegido)*** | Conjunto de nodos autónomos **sin memoria compartida** ni **reloj global compartido**, que se comunican mediante mensajes por red y se presentan como un sistema coherente. | **Fallos parciales independientes:** un nodo puede caer o reiniciarse sin derribar al resto. | **Adoptado:** permite aislar `central`, `tienda-1`, `tienda-2` y `portal-web` en dominios de fallo separados. |

Para presentar al sistema distribuido como una unidad coherente ante compradores, tiendas y choferes, la arquitectura persigue las **7 transparencias** del diseño distribuido (*Acceso, Ubicación, Concurrencia, Replicación, Fallos, Migración y Escalado*), teniendo en cuenta su costo inherente en latencia, complejidad operativa y tráfico de red.

### 2.2 Modelo de ejecución dentro de "Distribuido"

Tal como establece el material teórico de Módulo 2, **Modelo de ejecución** no es un eje paralelo a la arquitectura de infraestructura, sino una clasificación **un nivel por debajo de la categoría Distribuido**:

| Modelo de ejecución | Organización entre nodos | Ventajas y límites | Decisión en Enviali |
|---|---|---|---|
| **Cliente-Servidor** | Roles fijos por interacción: un cliente inicia la petición y un único servidor responde concentrando la lógica y los datos. | Simple y con control centralizado, pero un único servidor se vuelve cuello de botella y SPOF. | **Insuficiente como topología única**, aunque su semántica petición-respuesta se reutiliza entre servicios. |
| **Peer-to-Peer (P2P)** | Todos los nodos actúan como cliente y servidor simultáneamente sin autoridad central (ej. BitTorrent, Blockchain). | Alta descentralización orgánica, pero gran complejidad en consenso y consistencia de datos. | **Descartado:** la tarificación volumétrica/zonal, el inventario por tienda y la validación OTP/PIN requieren reglas de negocio autoritativas y auditables. |
| **Microservicios *(Elegido)*** | El sistema se descompone en servicios pequeños y autónomos con responsabilidad acotada, comunicación por red y **base de datos propia por servicio**. | Despliegue, escalado y aislamiento de fallos independientes por servicio; mayor complejidad operativa de red. | **Adoptado:** separa el dominio tarifario/logístico (`central`), cada comercio (`tienda-1`, `tienda-2`) y la capa de presentación SSR (`portal-web`). |

> **Precisión conceptual (Módulo 2, pág. 23):** *Microservicios no reemplaza al modelo Cliente-Servidor, sino que lo aplica repetidamente entre servicios autónomos*. En Enviali, `portal-web` actúa como cliente HTTP frente a `central`, `tienda-1` y `tienda-2` al consultar `/health`, manteniendo cada uno su propio proceso y persistencia. Además, la combinación de **contenedores Docker** (backend local) con **Serverless/Edge** (**Vercel Hobby** para `portal_web/`) sigue directamente la evolución contemporánea descripta en la cátedra.

---

## 3. Justificación en el Caso de Uso y Alcance Incremental

### 3.1 Por qué Microservicios + Persistencia Heterogénea resuelve el problema de Enviali

En un escenario multi-ecommerce realista (indumentaria, alimentos, despacho logístico), acoplar todos los catálogos y la logística en una misma aplicación o base de datos genera un punto único de falla y bloquea despliegues independientes:

1. **Motores de base de datos separados por dominio:**
   - **Nodo Central (`central` → `postgres-central`, PostgreSQL 16):** requiere integridad transaccional relacional, control optimista concurrente (`version` en M3) y capacidad de escalado horizontal sin estado compartido cuando múltiples instancias (`--scale central=3` en M6) compartan el almacén maestro.
   - **Nodos E-commerce (`tienda-1` y `tienda-2` → SQLite aislado en volúmenes `tienda1_data` y `tienda2_data`):** cada tienda corre la misma imagen parametrizada (`enviali-ecommerce:local`) con su propia base de datos local aislada (`/data/tienda.db`), sin acceso directo a PostgreSQL ni dependencia (`depends_on`) respecto de `central`.
2. **Aislamiento de fallos en la capa pública (`portal-web` / Vercel Hobby):**
   - `portal_web/` no tiene base de datos ni ORM pesados (`FastAPI + Jinja2 + httpx`). Consulta en paralelo los endpoints `/health` con un timeout acotado (`HEALTH_TIMEOUT_SECONDS=2.0`) y captura errores de red (`httpx.HTTPError`), degradando individualmente el nodo caído a `DOWN` sin propagar errores `HTTP 500` al usuario final.
3. **Costo operativo \$0 y despliegue limpio en Vercel Hobby:**
   - Configurando **`Root Directory = portal_web`** en Vercel Hobby (`https://enviali.vercel.app`), el portal público queda físicamente desacoplado de Docker y de PostgreSQL, mientras los nodos locales se exponen opcionalmente para demos mediante **Cloudflare Tunnel (`cloudflared`)**.

### 3.2 Alcance incremental explícito (M2 vs. M3–M6)

Como advierte el teórico de Módulo 2 (*"¿Separar en nodos ya te da alta disponibilidad?"*, pág. 12), **distribuir componentes en nodos separados es condición necesaria, pero no suficiente por sí sola para lograr tolerancia total a fallos**; la alta disponibilidad completa exige redundancia y replicación de datos, incorporadas progresivamente en módulos posteriores:

```mermaid
flowchart LR
    M2["M2 · Infraestructura (Actual · v2-infraestructura)\nSeparación física real: 5 contenedores en enviali-net\nPostgreSQL Central + SQLite aislado por tienda\nArranque/parada autónoma + Portal Vercel Hobby"]
    M3["M3 · Comunicación (v3-comunicacion)\nREST síncrono (cotizar/crear)\nRedis Pub/Sub asíncrono (réplicas SQLite)\nControl optimista por versión (HTTP 409)"]
    M4["M4 · Middleware (v4-middleware)\nContratos OpenAPI/Swagger\nAPI Gateway (Nginx)\nService Registry en Redis con TTL"]
    M5["M5 · Seguridad (v5-seguridad)\nJWT (TIENDA/CHOFER) + OTP/PIN 4 dígitos\nHTTPS/TLS (Vercel + Nginx autofirmado)\nFailover completo de tracking + STRIDE"]
    M6["M6 · Patrones y Escalabilidad (v6-final)\nCircuit Breaker + Retry/Caché Redis\nBalanceo Nginx (--scale central=3)\nPruebas de carga Locust y Demo Final"]

    M2 --> M3 --> M4 --> M5 --> M6
```

En consecuencia, el alcance estricto de **M2** incluye exclusivamente los **5 contenedores base** (`postgres-central`, `central`, `tienda-1`, `tienda-2`, `portal-web`). El broker **Redis** ingresa en **M3 (`v3-comunicacion`)** y el gateway **Nginx** en **M4 (`v4-middleware`)**.

---

## 4. Topología Física Real Implementada en M2

### 4.1 Diagrama de topología física (`enviali-net` + Vercel Hobby)

```mermaid
flowchart LR
    subgraph Cloud["Capa Pública Gratuita ($0 · HTTPS)"]
        USR["Usuario / Evaluador\n(Navegador Web)"]
        VER["Portal Web Enviali\nVercel Hobby (https://enviali.vercel.app)\nFastAPI + Jinja2 + HTMX\nRoot Directory: portal_web"]
        CFD["Cloudflare Tunnel (cloudflared)\nExposición HTTPS opcional para demos"]
        USR -->|HTTPS| VER
        VER -.->|HTTPS en demos públicas| CFD
    end

    subgraph DockerHost["Infraestructura Distribuida Local (Docker Compose · red enviali-net)"]
        PW["portal-web\nFastAPI + Jinja2 + httpx\nHost :8080 -> :8000\nSin BD / Sin depends_on"]
        CEN["central\nFastAPI + SQLAlchemy 2.x\nHost :8000 -> :8000\nSin container_name fijo"]
        PG[("postgres-central\npostgres:16-alpine\nInterno :5432\nVol: postgres_central_data")]
        T1["tienda-1 (Indumentaria)\nimg: enviali-ecommerce:local\nHost :8001 -> :8000\nSin depends_on"]
        DB1[("SQLite Tienda 1\n/data/tienda.db\nVol: tienda1_data")]
        T2["tienda-2 (Alimentos)\nimg: enviali-ecommerce:local\nHost :8002 -> :8000\nSin depends_on"]
        DB2[("SQLite Tienda 2\n/data/tienda.db\nVol: tienda2_data")]

        PW -->|GET http://central:8000/health| CEN
        PW -->|GET http://tienda-1:8000/health| T1
        PW -->|GET http://tienda-2:8000/health| T2
        CEN -->|psycopg · depends_on healthy| PG
        T1 --- DB1
        T2 --- DB2
        CFD -.->|Opcional| CEN
        CFD -.->|Opcional| T1
        CFD -.->|Opcional| T2
    end
```

### 4.2 Inventario de contenedores, red y volúmenes (`docker-compose.yml`)

| Servicio Compose | Imagen / Build | Puerto Host:Contenedor | Persistencia / Volumen | `depends_on` |
|---|---|---|---|---|
| `postgres-central` | `postgres:16-alpine` | Interno `5432` en `enviali-net` | Volumen `postgres_central_data` → `/var/lib/postgresql/data` | — (`healthcheck`: `pg_isready`) |
| `central` | `./services/central` (`python:3.12-slim`) | `${CENTRAL_PORT:-8000}:8000` | Tabla `tarifas_zona` en `postgres-central` (3 zonas seed) | `postgres-central` (`service_healthy`) |
| `tienda-1` | `./services/ecommerce` (`enviali-ecommerce:local`) | `${TIENDA1_PORT:-8001}:8000` | Volumen `tienda1_data` → `/data/tienda.db` (tabla `productos`, 2 SKUs) | **Ninguna** |
| `tienda-2` | `./services/ecommerce` (`enviali-ecommerce:local`) | `${TIENDA2_PORT:-8002}:8000` | Volumen `tienda2_data` → `/data/tienda.db` (tabla `productos`, 2 SKUs) | **Ninguna** |
| `portal-web` | `./portal_web` (`python:3.12-slim`) | `${PORTAL_PORT:-8080}:8000` | Stateless (sin base de datos ni volumen) | **Ninguna** |

> **Preparación para escalado futuro (M6):** el servicio `central` omite intencionalmente `container_name` en `docker-compose.yml`, evitando colisiones cuando en el Módulo 6 se ejecute `docker compose up --scale central=3`. Asimismo, `tienda-1` y `tienda-2` comparten la imagen `enviali-ecommerce:local` parametrizada vía variables de entorno (`STORE_ID`, `STORE_NAME`, `STORE_RUBRO`, `DB_PATH`).

### 4.3 Contratos de endpoints M2 y variables de entorno (`.env.example`)

| Servicio | Endpoints expuestos | Contrato verificado |
|---|---|---|
| `central` | `GET /health`, `GET /info` | `/health` ejecuta `SELECT 1` y `COUNT(*)` sobre `tarifas_zona` (devuelve `503` si falla PostgreSQL); `/info` expone `execution_model: "microservicios"`, `hostname` y `network: "enviali-net"`. |
| `tienda-1` / `tienda-2` | `GET /health`, `GET /info` | `/health` ejecuta `SELECT 1` y `COUNT(*)` sobre `productos` en su SQLite aislado (devuelve `503` si falla SQLite); `/info` expone `store_id`, `rubro`, `db_path` y `execution_model: "microservicios"`. |
| `portal-web` | `GET /`, `GET /partials/nodos`, `GET /health` | Consulta `/health` de los 3 nodos en paralelo (`httpx.AsyncClient` con `HEALTH_TIMEOUT_SECONDS=2.0`); renderiza SSR con Jinja2 + PicoCSS CDN + HTMX CDN sin propagar `HTTP 500` ante nodos caídos. |

---

## 5. Evidencia Reproducible en Segunda Máquina (`@gabexe`)

Todas las pruebas fueron ejecutadas desde cero el **28/11/2026** en el equipo de Guillermo Gabriel Gimenez (`@gabexe`) tras sincronizar `main` (`1be9d1c`), con **Docker `29.9.2`** y **Docker Compose `5.6.1`**.

### 5.1 Arranque limpio y estado de contenedores

```bash
cp .env.example .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

```text
NAME                         IMAGE                     COMMAND                  SERVICE            CREATED          STATUS                    PORTS
enviali-central-1            enviali-central           "uvicorn app:app --h…"   central            41 seconds ago   Up 24 seconds             0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp
enviali-portal-web-1         enviali-portal-web        "uvicorn app:app --h…"   portal-web         42 seconds ago   Up 39 seconds             0.0.0.0:8080->8000/tcp, [::]:8080->8000/tcp
enviali-postgres-central-1   postgres:16-alpine        "docker-entrypoint.s…"   postgres-central   42 seconds ago   Up 40 seconds (healthy)   5432/tcp
enviali-tienda-1-1           enviali-ecommerce:local   "uvicorn app:app --h…"   tienda-1           42 seconds ago   Up 39 seconds             0.0.0.0:8001->8000/tcp, [::]:8001->8000/tcp
enviali-tienda-2-1           enviali-ecommerce:local   "uvicorn app:app --h…"   tienda-2           42 seconds ago   Up 40 seconds             0.0.0.0:8002->8000/tcp, [::]:8002->8000/tcp
```

### 5.2 Verificación de nodos autónomos, `hostname`s y motores de BD distintos

```json
// GET http://localhost:8000/health
{"status":"ok","service":"central","hostname":"d414d10929e6","db_engine":"postgresql","tarifas_count":3}

// GET http://localhost:8000/info
{"service":"central","role":"Nodo Central Enviali","execution_model":"microservicios","hostname":"d414d10929e6","db_engine":"postgresql","network":"enviali-net"}

// GET http://localhost:8001/health
{"status":"ok","service":"tienda-1","store_id":"tienda-1","store_name":"Tienda 1 - Indumentaria","rubro":"indumentaria","hostname":"c0329178712d","db_engine":"sqlite","db_path":"/data/tienda.db","productos_count":2}

// GET http://localhost:8002/health
{"status":"ok","service":"tienda-2","store_id":"tienda-2","store_name":"Tienda 2 - Alimentos","rubro":"alimentos","hostname":"78dcfbc24e77","db_engine":"sqlite","db_path":"/data/tienda.db","productos_count":2}

// GET http://localhost:8080/health
{"status":"ok","service":"portal-web","hostname":"25d700c273f3"}
```

En paralelo se verificó el despliegue vivo en **Vercel Hobby**:
- `GET https://enviali.vercel.app/` → `HTTP 200`
- `GET https://enviali.vercel.app/partials/nodos` → `HTTP 200`
- `GET https://enviali.vercel.app/health` → `HTTP 200` (`{"status":"ok","service":"portal-web","hostname":"169.254.26.1"}`)

### 5.3 Prueba física de independencia y degradación controlada (`docker compose stop central`)

Al detener exclusivamente el contenedor `central`, ambos nodos e-commerce y el portal web permanecieron operativos (`HTTP 200`), registrando la degradación parcial de `3 / 3` a `2 / 3`:

```bash
docker compose stop central
curl -sS -m 3 http://localhost:8000/health
# curl: (7) Failed to connect to localhost:8000 after 0 ms: Could not connect to server

curl -fsS http://localhost:8001/health
# {"status":"ok","service":"tienda-1",...,"hostname":"c0329178712d","db_engine":"sqlite","productos_count":2}

curl -fsS http://localhost:8002/health
# {"status":"ok","service":"tienda-2",...,"hostname":"78dcfbc24e77","db_engine":"sqlite","productos_count":2}

curl -fsS -o /dev/null -w "HTTP %{http_code}\n" http://localhost:8080/
# HTTP 200

curl -fsS http://localhost:8080/partials/nodos
```

Fragmento HTML verificado devuelto por `GET http://localhost:8080/partials/nodos`:
```html
<strong>Nodos operativos: 2 / 3</strong>
...
<td><strong>Nodo Central</strong></td> ... <ins>DOWN</ins> ... <td><small>ConnectError</small></td>
<td><strong>Tienda 1</strong></td> ... <mark>UP</mark> ... <td><code>c0329178712d</code></td><td>sqlite</td><td>2 productos</td>
<td><strong>Tienda 2</strong></td> ... <mark>UP</mark> ... <td><code>78dcfbc24e77</code></td><td>sqlite</td><td>2 productos</td>
```

Tras ejecutar `docker compose start central`, el nodo central recuperó `{"status":"ok","service":"central","hostname":"d414d10929e6","db_engine":"postgresql","tarifas_count":3}` y `/partials/nodos` volvió automáticamente a `Nodos operativos: 3 / 3` con los tres nodos en estado `UP`.

### 5.4 Suites de pruebas automatizadas (`9 passed`)

```bash
docker compose exec -T central python -m pytest -v
# tests/test_central.py::test_health_and_seed_idempotency PASSED
# tests/test_central.py::test_info_endpoint PASSED
# tests/test_central.py::test_health_returns_503_when_db_fails PASSED
# ========================= 3 passed, 1 warning in 1.54s =========================

docker compose exec -T tienda-1 python -m pytest -v
# tests/test_ecommerce.py::test_isolated_sqlite_per_store_and_idempotent_seed PASSED
# tests/test_ecommerce.py::test_info_endpoint PASSED
# tests/test_ecommerce.py::test_health_returns_503_when_db_fails PASSED
# ========================= 3 passed, 1 warning in 1.32s =========================

docker compose exec -T portal-web python -m pytest -v
# tests/test_portal.py::test_portal_health PASSED
# tests/test_portal.py::test_index_muestra_todos_los_nodos_up PASSED
# tests/test_portal.py::test_degradacion_limpia_cuando_central_esta_caido PASSED
# ========================= 3 passed, 1 warning in 0.67s =========================
```

---

## 6. Mapeo con los 5 Criterios Oficiales de Entrega 2

| Criterio oficial (Entrega 2) | Estado | Evidencia en el repositorio |
|---|---|---|
| 1. Hay al menos dos nodos separados funcionando (contenedores o procesos distintos). | Cumplido | 5 contenedores activos en `docker-compose.yml` (`central`, `tienda-1`, `tienda-2`, `portal-web`, `postgres-central`) con `hostname` distintos verificados en `/health`. |
| 2. La separación es real: cada nodo puede iniciarse/detenerse de forma independiente. | Cumplido | `tienda-1`, `tienda-2` y `portal-web` sin `depends_on` hacia `central`; validado físicamente con `docker compose stop central` y `start central`. |
| 3. Se identificó el modelo de ejecución elegido (cliente-servidor / P2P / microservicios). | Cumplido | **Arquitectura Distribuida → Modelo de ejecución: Microservicios** (Sección 2 y endpoint `/info` en `central`, `tienda-1` y `tienda-2`). |
| 4. El modelo de ejecución elegido está justificado en función del caso de uso. | Cumplido | Aislamiento de dominios de falla y motores separados (**PostgreSQL** en Central vs. **SQLite** por tienda), con alcance incremental documentado hacia M3–M6 (Sección 3). |
| 5. El `README.md` explica cómo levantar el entorno localmente (paso a paso). | Cumplido | Guía completa probada en [`README.md`](../../README.md) junto con despliegue vivo en **Vercel Hobby** (`https://enviali.vercel.app`). |

# Entrega 6 — Informe de Patrones de Diseño y Escalabilidad (Módulo 6)

**Proyecto:** Enviali — Plataforma Distribuida de Logística y Tracking de Envíos  
**Asignatura:** Programación Distribuida y Componentes · Grupo N° 10 · Temática #9 (*Logística y tracking de envíos*)  
**Enfoque de evaluación:** *Evitar fallos en cascada y repetición de carga mediante patrones distribuidos formales, escalado horizontal stateless detrás de un balanceador y medición reproducible bajo carga.*

---

## 1. Datos Generales y Objetivo de Entrega 6

| Campo | Detalle |
|---|---|
| **Integrantes y rol en Sprint 6 (M6)** | **Mateo Agustin Gomes** (`@MateoG-2004`, Leg. `177320`) — Lead Developer M6 · **Guillermo Gabriel Gimenez** (`@gabexe`, Leg. `179794`) — Reviewer / QA M6 + Diseñador UI `portal_web/` |
| **Tag / Release objetivo** | `v6-final` (entrega final integrada sobre rama protegida `main`) |
| **Fecha de informe** | 01/12/2026 |
| **Repositorio GitHub** | https://github.com/MateoG-2004/enviali |
| **Portal Web Público (\$0 · Vercel Hobby)** | https://enviali.vercel.app (`Root Directory = portal_web`) |
| **Tablero Scrum (GitHub Projects)** | https://github.com/users/MateoG-2004/projects/1 |
| **Releases previos certificados** | [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto) · [`v1-arquitectura`](https://github.com/MateoG-2004/enviali/releases/tag/v1-arquitectura) · [`v2-infraestructura`](https://github.com/MateoG-2004/enviali/releases/tag/v2-infraestructura) · [`v3-comunicacion`](https://github.com/MateoG-2004/enviali/releases/tag/v3-comunicacion) · [`v4-middleware`](https://github.com/MateoG-2004/enviali/releases/tag/v4-middleware) · [`v5-seguridad`](https://github.com/MateoG-2004/enviali/releases/tag/v5-seguridad) |

La **Entrega 6 (`0.6.0`)** cierra la evolución de la plataforma integrando:
1. **Patrones de diseño distribuido aplicados y formalizados** (*Proxy de Caché en Redis*, *Circuit Breaker + Retry con backoff exponencial y fallback SQLite*, *Reverse Proxy / Fachada* y *Observador distribuido*).
2. **Escalado horizontal real** (`docker compose up -d --scale central=3`) con Nginx Load Balancer, resolución DNS dinámica y bootstrap serializado en PostgreSQL.
3. **Pruebas de carga reproducibles con Locust** (`1` instancia vs `3` instancias de `central`), contrastando latencias `p50`/`p95`/`p99`, throughput (`RPS`), tasa de errores, aciertos de caché e identificación del cuello de botella.
4. **Visibilidad operativa en `portal_web/`:** panel en tiempo real de Circuit Breaker, métricas de Caché Redis y multi-réplica en Service Registry (`HTTP 200` garantizado en Vercel Hobby aun sin túnel).

---

## 2. Patrones de Diseño Distribuido Aplicados (Problema → Solución → Consecuencias)

### 2.1 Patrón 1: Proxy de Caché en Redis (`services/central/app.py`)

- **Problema:** Las cotizaciones tarifarias repetitivas (`POST /api/v1/cotizar`) y las consultas frecuentes de seguimiento (`GET /api/v1/envios/{tracking_code}`) recalculaban reglas tarifarias y consultaban `PostgreSQL 16` en cada petición, generando carga redundante y contención de lectura al aumentar la concurrencia o escalar réplicas.
- **Solución:** Se implementó `_RedisCacheProxy` sobre `redis:7-alpine` como capa intermedia *cache-aside* compartida entre todas las réplicas de `central`:
  - Claves determinísticas con TTL acotado (`CACHE_TTL_SECONDS=60`): `enviali:cache:cotizar:{zona}:{largo}:{ancho}:{alto}:{peso}` y `enviali:cache:envio:{tracking_code}`.
  - **Invalidación explícita:** toda transición de estado exitosa en `_aplicar_transicion_estado` (`PATCH /api/v1/envios/{tracking_code}/estado` y `POST /api/v1/envios/{tracking_code}/entregar`) ejecuta `delete` e incrementa `enviali:cache:metrics:invalidations` tras el `commit` en PostgreSQL, evitando servir estados obsoletos.
  - **Métricas de cluster:** los contadores `hits`, `misses` e `invalidations` residen en Redis (`INCR` / `MGET`) y se exponen junto con `instance_id` en `GET /api/v1/resiliencia/cache`.
- **Consecuencias:**
  - *(+) Reducción directa sobre PostgreSQL:* con tráfico repetitivo se registró **`99.51%`–`99.52%` de aciertos (`hit_ratio`)**, reduciendo el `p95` de `/cotizar` y `/envios/{code}` hasta **`16 ms`** bajo 3 réplicas.
  - *(+) Consistencia compartida en escalado horizontal:* las 3 instancias de `central` comparten caché e invalidaciones sin estado local en RAM.
  - *(-) Tolerancia controlada a staleness / fallback:* si Redis queda inaccesible (`RedisError`), el proxy degrada limpiamente consultando PostgreSQL de forma directa (`enabled: false` en `/resiliencia/cache`).

### 2.2 Patrón 2: Circuit Breaker (`pybreaker`) + Retry Exponencial + Fallback SQLite (`services/ecommerce/app.py`)

- **Problema:** Cuando `central` sufre latencia elevada, reinicios o caída total, las llamadas síncronas desde `tienda-1` y `tienda-2` (`POST /checkout`, `POST /replica/reconciliar`) pueden agotar el pool de conexiones HTTP, bloquear workers y provocar fallos en cascada en las tiendas.
- **Solución:** Se encapsuló toda invocación protegida hacia `central` en `_run_with_resilience`:
  - **Retry con backoff exponencial:** hasta `RETRY_MAX_ATTEMPTS=2` reintentos (`0.2s`, `0.4s`) únicamente ante errores de red (`httpx.HTTPError`) o respuestas `5xx` de servidor; **nunca reintenta errores cliente `4xx`**.
  - **Circuit Breaker (`pybreaker.CircuitBreaker`):** umbral `CB_FAIL_MAX=3` fallos consecutivos (tras agotar reintentos) y ventana `CB_RESET_TIMEOUT=15` segundos.
    - En estado **`open`**, corta *fail-fast* (`CircuitBreakerError` → `HTTP 503` con detalle `circuit_breaker_open`) sin tocar red, retries ni descontar stock local.
    - Pasado el timeout, transiciona a **`half-open`** para sondear recuperación y vuelve a **`closed`** si la operación tiene éxito (o reabre a **`open`** si vuelve a fallar).
  - **Fallback explícito SQLite:** `GET /replica/tracking/{tracking_code}` permanece operando directo sobre SQLite local en `HTTP 200` y `GET /failover/status` reporta el modo `failover_sqlite` junto con el estado en tiempo real de `GET /resiliencia/circuit-breaker`.
- **Consecuencias:**
  - *(+) Aislamiento total frente a fallos de Central:* evita hilos bloqueados y preserva consistencia transaccional de stock/órdenes en SQLite.
  - *(-) Rechazo rápido controlado de nuevos checkouts mientras Central permanece caído:* decisión deliberada para garantizar trazabilidad centralizada sin emitir `tracking_code` huérfanos.

### 2.3 Patrones Estructurales y de Comunicación Consolidados (M3–M5)

| Patrón | Implementación en Enviali | Problema que resuelve | Consecuencia principal |
|---|---|---|---|
| **Reverse Proxy / Fachada** | Nginx `gateway` (`:8443` TLS 1.2/1.3, `:8090` → `301`) | Punto único de entrada HTTPS con HSTS, terminación TLS (CA interna) y ocultamiento de puertos internos de réplicas. | Desacopla topología física (`--scale central=3`) de consumidores y centraliza `proxy_next_upstream`. |
| **Observador Distribuido** | Redis Pub/Sub (`enviali:eventos:envios`) + workers `asyncio` | Propaga cambios de estado sin acoplamiento síncrono desde Central hacia `tienda-1` y `tienda-2`. | Réplicas SQLite eventuales con idempotencia causal (`incoming_version > version_central`). |

---

## 3. Vistas 4+1 (Desarrollo y Procesos · M6)

### 3.1 Vista de Desarrollo (Módulos y Patrones `0.6.0`)

```mermaid
flowchart LR
    PW["portal_web (SSR FastAPI + HTMX)"] -->|HTTPS / HTTP| GW["infra/nginx (Reverse Proxy + LB)"]
    EC["services/ecommerce (tienda-1 / tienda-2)"] -->|"pybreaker + Retry Backoff"| GW
    EC -->|"Fallback lectura 200"| SQL[("SQLite aislado por tienda")]
    GW -->|"DNS Dinámico 127.0.0.11 + proxy_next_upstream"| C1["central-1 (FastAPI 0.6.0)"]
    GW --> C2["central-2 (FastAPI 0.6.0)"]
    GW --> C3["central-3 (FastAPI 0.6.0)"]
    C1 & C2 & C3 -->|"_RedisCacheProxy + Service Registry + Pub/Sub"| RED[("Redis 7")]
    C1 & C2 & C3 -->|"pg_advisory_lock + Pool SQLAlchemy"| PG[("PostgreSQL 16")]
```

### 3.2 Vista de Procesos (Flujo de Resiliencia y Balanceo en Tiempo de Ejecución)

```mermaid
sequenceDiagram
    participant T as "ecommerce (tienda-1)"
    participant CB as "pybreaker + Retry"
    participant GW as "Nginx Gateway (:443 TLS)"
    participant C as "central (1..3)"
    participant R as "Redis Cache"
    participant PG as "PostgreSQL 16"

    T->>CB: Solicitud protegida (POST /checkout o /reconciliar)
    alt Circuito OPEN y timeout vigente
        CB-->>T: Fail-fast HTTP 503 (circuit_breaker_open) + SQLite fallback 200
    else Circuito CLOSED o HALF-OPEN
        CB->>GW: Request HTTPS TLS 1.2/1.3 (con retry backoff ante 5xx/red)
        GW->>C: Round-robin DNS (proxy_next_upstream ante error/502/503/504)
        C->>R: GET cache key
        alt Cache HIT
            R-->>C: Payload cacheado + INCR hits
            C-->>T: HTTP 200 (sin consultar PostgreSQL)
        else Cache MISS o escritura
            C->>PG: Query / Transacción optimista
            PG-->>C: Resultado confirmado
            C->>R: SETEX (o DELETE + INCR invalidations en mutación)
            C-->>T: HTTP 200 / 201 (resetea fail_counter en pybreaker)
        end
    end
```

---

## 4. Escalado Horizontal (`--scale central=3`) y Balanceo Nginx

Para habilitar el escalado horizontal sin colisiones ni estado en memoria local de procesos:
1. **Arquitectura stateless:** la autenticación se valida con firma **JWT `HS256`**, el historial/estado transaccional reside en **`postgres-central`**, y el caché de lecturas más el Service Registry viven en **`redis`**.
2. **Eliminación de puerto fijo de host (`docker-compose.yml`):** `central` dejó de publicar `${CENTRAL_PORT:-8000}:8000` y pasó a `expose: ["8000"]` sobre `enviali-net`, evitando errores de *bind* cuando coexisten `central-1`, `central-2` y `central-3`.
3. **Bootstrap concurrente seguro (`pg_advisory_lock`):** al arrancar en frío con `docker compose down -v && docker compose up -d --scale central=3`, las 3 réplicas serializan `Base.metadata.create_all()` y el seed inicial (`tarifas_zona` + `usuarios`) mediante `SELECT pg_advisory_lock(918273645)` en PostgreSQL.
4. **Balanceo y tolerancia a réplica caída (`infra/nginx/nginx.conf`):**
   - `resolver 127.0.0.11 valid=5s ipv6=off;` resuelve dinámicamente todas las IPs del servicio `central`.
   - `proxy_next_upstream error timeout http_502 http_503 http_504;` (`proxy_next_upstream_tries 3;`) reintenta automáticamente en otra réplica saludable si una instancia falla o está reiniciando.
   - `X-Upstream-Addr` y `instance_id` en `/api/v1/resiliencia/cache` permiten observar en vivo la rotación entre las 3 réplicas (`central-1..3`).
5. **Service Registry multi-réplica:** `GET /api/v1/registry/central` lista simultáneamente los `3` `instance_id` distintos (con heartbeat cada `5s` y expiración automática TTL `15s` si una réplica cae), reflejado en `portal_web/` como `"Central escalado · 3 réplicas activas"`.

---

## 5. Pruebas de Carga con Locust (`1` vs. `3` Instancias de `central`)

### 5.1 Metodología y Escenario Reproducible

- **Herramienta:** suite aislada en [`loadtest/locustfile.py`](../../loadtest/locustfile.py) ejecutada mediante el contenedor oficial `locustio/locust` conectado a `enviali-net`, atacando `https://gateway` con validación TLS real sobre `enviali-ca.crt` (`REQUESTS_CA_BUNDLE=/certs/enviali-ca.crt`, sin `verify=False`).
- **Carga aplicada:** `40` usuarios concurrentes (`-u 40`), rampa `10` usuarios/s (`-r 10`), duración `30s` (`-t 30s`), `wait_time = between(0.1, 0.4)`.
- **Mezcla ponderada de peticiones (`EnvialiApiUser`):**
  - `POST /api/v1/cotizar` (peso `5`, 3 payloads repetidos → Caché Redis)
  - `GET /api/v1/envios/{tracking_code}` (peso `4`, pool de códigos activos → Caché Redis)
  - `GET /api/v1/registry` (peso `2` → Service Registry Redis)
  - `GET /api/v1/envios` (peso `1`, JWT Bearer → consulta directa PostgreSQL)
  - `POST /api/v1/envios` (peso `1`, JWT Bearer → escritura transaccional PostgreSQL + Redis Pub/Sub)

### 5.2 Comparativa Global (`run_1_stats.csv` vs. `run_3_stats.csv`)

| Métrica Global (`Aggregated`) | 1 Instancia `central` | 3 Instancias (`--scale central=3`) | Variación |
|---|---|---|---|
| **Peticiones completadas (CSV 30s)** | `3.901` | `4.230` | **`+8.43%`** |
| **Tasa de errores** | `0` (`0.00%`) | `0` (`0.00%`) | `0.00%` |
| **Throughput (`RPS`)** | `134.19 req/s` | `145.55 req/s` | **`+8.47%`** |
| **Latencia Mediana (`p50`)** | `22 ms` | `10 ms` | **`-54.55%`** |
| **Latencia Promedio (`Avg`)** | `37.42 ms` | `17.79 ms` | **`-52.46%`** |
| **Latencia `p95`** | `98 ms` | `33 ms` | **`-66.33%`** *(~3× menor)* |
| **Latencia `p99`** | `400 ms` | `97 ms` | **`-75.75%`** *(~4.1× menor)* |
| **Caché Redis (`hits / misses / hit_ratio`)** | `2.659 / 13` (**`0.9951`**) | `2.889 / 14` (**`0.9952`**) | Estable (`~99.5%`) |

### 5.3 Desglose por Endpoint (`p50` / `p95` / `RPS`)

| Endpoint | Capa dominante | 1× `central` (`p50` / `p95` / `RPS`) | 3× `central` (`p50` / `p95` / `RPS`) | Mejora en `p95` |
|---|---|---|---|---|
| `POST /api/v1/cotizar` | Proxy Caché Redis | `16 ms` / `54 ms` / `51.63` | `8 ms` / `16 ms` / `53.99` | **`-70.37%`** |
| `GET /api/v1/envios/[tracking_code]` | Proxy Caché Redis | `17 ms` / `54 ms` / `37.91` | `8 ms` / `16 ms` / `43.32` | **`-70.37%`** |
| `GET /api/v1/registry` | Redis `SCAN` + TTL | `31 ms` / `130 ms` / `20.50` | `14 ms` / `31 ms` / `21.68` | **`-76.15%`** |
| `GET /api/v1/envios` | Lectura PostgreSQL | `44 ms` / `110 ms` / `11.15` | `19 ms` / `34 ms` / `11.73` | **`-69.09%`** |
| `POST /api/v1/envios` | Escritura PostgreSQL + Pub/Sub | `63 ms` / `140 ms` / `10.25` | `28 ms` / `48 ms` / `12.08` | **`-65.71%`** |
| `POST /api/v1/auth/login` | `bcrypt` (CPU-bound) | `620 ms` / `750 ms` / `1.38` | `510 ms` / `680 ms` / `1.38` | `-9.33%` |

### 5.4 Análisis del Cuello de Botella y Efecto Combinado de Caché + Escalado

1. **Impacto dominante en latencia de cola (`p95`/`p99`):** aunque el `wait_time` (`0.1–0.4s`) acotó el `RPS` máximo cercano a `~145 req/s`, distribuir `40` clientes TLS concurrentes entre 3 procesos independientes de `central` eliminó la contención del *event loop* único de Uvicorn: la mediana cayó de **`22 ms` a `10 ms`** y el **`p95` bajó un `66.3%` (`98 ms → 33 ms`)** con **`0` errores**.
2. **Ahorro real del Proxy de Caché Redis:** `2.889` lecturas repetitivas en `30s` fueron resueltas desde Redis (`hit_ratio = 99.52%`) con `p95 = 16 ms` sin ejecutar consultas SQL ni cálculos `Decimal` repetidos contra `postgres-central`.
3. **Cuellos de botella identificados:**
   - **Cómputo criptográfico (`POST /api/v1/auth/login`):** `bcrypt` es intencionalmente intensivo en CPU (`p50 = 510 ms`, `p95 = 680 ms`). Bajo 1 sola réplica satura momentáneamente el worker durante logins simultáneos (`p99` global en `400 ms`); en producción las tiendas amortizan esto cacheando el JWT en `_CentralTokenProvider`.
   - **Base de datos central (`postgres-central`):** todas las rutas sin caché (`GET /api/v1/envios` `p95 = 34 ms` y `POST /api/v1/envios` `p95 = 48 ms`) mantienen `2×–3×` la latencia de Redis y siguen convergiendo en una única instancia primaria de PostgreSQL. Escalar `central` más allá de 3 réplicas terminará saturando conexiones/IOPS de `postgres-central`, lo cual requeriría *connection pooling* externo (`PgBouncer`) o réplicas de solo lectura si el sistema creciera.

---

## 6. Comandos Reproducibles de Escalado y Prueba de Carga

```bash
# 1. Levantar la arquitectura escalada con 3 réplicas de Central
cp .env.example .env
docker compose down -v && docker compose up --build -d --scale central=3

# 2. Verificar 3 réplicas activas en Service Registry y balanceo en Nginx Gateway
docker compose cp gateway:/certs-public/enviali-ca.crt /tmp/enviali-ca.crt
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/api/v1/registry/central
curl --cacert /tmp/enviali-ca.crt -fsS https://localhost:8443/api/v1/resiliencia/cache

# 3. Ejecutar la suite Locust contra https://gateway validando la CA interna
mkdir -p /tmp/locust-out && chmod 777 /tmp/locust-out
docker run --rm --network enviali-net \
  -v "$PWD/loadtest:/mnt/locust:ro" \
  -v enviali_tls_ca_public:/certs:ro \
  -v /tmp/locust-out:/out \
  -e REQUESTS_CA_BUNDLE=/certs/enviali-ca.crt \
  locustio/locust -f /mnt/locust/locustfile.py \
  --headless -H https://gateway -u 40 -r 10 -t 30s --csv=/out/run_3

# 4. Limpiar entorno temporal
rm -rf /tmp/locust-out /tmp/enviali-ca.crt
docker compose down -v
```

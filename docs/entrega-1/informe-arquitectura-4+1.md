# Entrega 1: Informe de Arquitectura de Software — Modelo 4+1 de Kruchten

**Proyecto:** Enviali — Plataforma Distribuida de Logística y Tracking de Envíos  
**Asignatura:** Programación Distribuida y Componentes  
**Grupo N°:** 10  
**Integrantes:**
- **Guillermo Gabriel Gimenez** — Legajo `179794` *(Lead en M1, M3 y M5 · Reviewer / QA en M2, M4 y M6)*
- **Mateo Agustin Gomes** — Legajo `177320` *(Lead en M2, M4 y M6 · Reviewer / QA en M1, M3 y M5)*

**Repositorio oficial:** [https://github.com/MateoG-2004/enviali](https://github.com/MateoG-2004/enviali)  
**Portal público ($0 · Vercel Hobby):** [https://enviali.vercel.app](https://enviali.vercel.app) (`*.vercel.app`)  
**Tag objetivo:** `v1-arquitectura` *(etapa de diseño sin código de aplicación)*

---

## 1. Problema a Resolver

### 1.1 Qué hace Enviali y para quién
**Enviali** es una plataforma distribuida que centraliza el cálculo tarifario de envíos (por peso volumétrico y zonas geográficas) y la trazabilidad de despachos para múltiples tiendas de comercio electrónico independientes, garantizando continuidad operativa en la consulta de seguimiento incluso ante la caída del nodo logístico central.

El sistema atiende a tres perfiles de actores claramente diferenciados:
1. **Tiendas e-commerce adheridas** (en el alcance inicial: `tienda-1` de *Indumentaria* y `tienda-2` de *Alimentos*, extensibles mediante registro dinámico): consumen un motor tarifario unificado al momento del checkout, registran sus despachos y mantienen una réplica local aislada con el estado de sus envíos.
2. **Compradores finales**: realizan compras en una tienda desde el portal web público (`https://enviali.vercel.app`), reciben su tarifa calculada de forma transparente, obtienen un **código de tracking** y un **código OTP/PIN de 4 dígitos** único para la recepción, y consultan el avance de su pedido sin interrupciones.
3. **Choferes y operadores de depósito**: utilizan la interfaz operativa para confirmar físicamente la recepción de paquetes en depósito y validar la entrega final en domicilio ingresando el PIN de 4 dígitos provisto por el comprador.

### 1.2 Eliminación del Single Point of Failure (SPOF) y del acoplamiento multi-ecommerce
En las arquitecturas logísticas monolíticas o estrictamente centralizadas, todas las tiendas dependen de forma síncrona y excluyente de un único servidor y una única base de datos para operar. Si ese nodo central sufre una caída de proceso, saturación o corte de red, se produce un **Single Point of Failure (SPOF)**: las tiendas dejan de mostrar el seguimiento a sus compradores y la operación comercial queda degradada.

Enviali elimina el SPOF y el acoplamiento fuerte mediante tres decisiones arquitectónicas:
- **Aislamiento de dominios de falla:** cada nodo e-commerce (`tienda-1`, `tienda-2`) corre en su propio contenedor autónomo con su propia base **SQLite** aislada (`Producto`, `OrdenLocal`, `TrackingReplica`).
- **Replicación asíncrona orientada a eventos:** cada transición de estado en el Nodo Central se propaga por **Redis Pub/Sub** hacia workers suscriptores embebidos en cada tienda.
- **Failover transparente en lecturas:** si el Nodo Central queda inaccesible, el portal web enruta las consultas de tracking directamente hacia la réplica SQLite local de la tienda correspondiente, manteniendo el servicio operativo sin interrupción.

### 1.3 Trazabilidad auditada y validación cruzada
Para evitar extravíos, registros apócrifos o estados inconsistentes entre tienda, depósito y destinatario, cada cambio de estado queda registrado en una bitácora inmutable (`HistorialEstado`) y se impone una **validación cruzada en dos etapas**:
1. **Doble check en depósito:** primero la tienda notifica el despacho saliente (`DESPACHADO_TIENDA`) y luego el chofer u operador de depósito escanea físicamente la carga al ingresarla (`EN_TRANSITO`), verificando concordancia de versión.
2. **Confirmación de entrega mediante OTP/PIN de 4 dígitos:** al crearse el envío se genera un PIN aleatorio de 4 dígitos cuyo hash (`otp_hash`) se almacena en PostgreSQL. El transportista solo puede transicionar el envío a `ENTREGADO` ingresando el PIN exacto que le dicta el comprador en destino.

---

## 2. Justificación y Correlato Laboral

### 2.1 Alineación con la Temática #9 de la cátedra
El proyecto responde a la **Temática #9: *Logística y tracking de envíos*** de la asignatura *Programación Distribuida y Componentes*. Este dominio resulta ideal para validar de extremo a extremo los pilares de la materia:
- **Heterogeneidad e independencia de nodos:** un núcleo logístico (`central`) que coordina múltiples aplicaciones cliente (`tienda-1`, `tienda-2`) y un portal público desacoplado (`portal_web`).
- **Comunicación híbrida:** REST síncrono cuando se requiere respuesta inmediata en checkout (cotización y alta de envío) y mensajería asíncrona **Redis Pub/Sub** para desacoplar la replicación de estados.
- **Consistencia bajo concurrencia:** control optimista mediante columna `version` (`HTTP 409 Conflict`) frente a actualizaciones simultáneas de estado.
- **Middleware, seguridad y tolerancia a fallas:** contratos OpenAPI/Swagger, API Gateway (Nginx), Service Registry con TTL en Redis, autenticación JWT por roles, cifrado HTTPS/TLS, **Circuit Breaker**, **Retry/Caché en Redis** y escalado horizontal (`--scale central=3`).

### 2.2 Correlato directo con la demanda del mercado laboral
El ecosistema actual de comercio electrónico y última milla en Argentina y Latinoamérica —representado por plataformas y operadores como **Mercado Envíos**, **Andreani**, **Correo Argentino** y operadores logísticos regionales— exige de forma cotidiana ingenieros capaces de diseñar e implementar sistemas con estas mismas características:
- Integración multi-tenant vía API Gateways y contratos OpenAPI tipados.
- Motores tarifarios basados en peso volumétrico y zonificación geográfica.
- Arquitecturas orientadas a eventos para desacoplar depósitos, transportistas y portales de seguimiento con alta disponibilidad frente a picos de demanda (eventos masivos como *Hot Sale* o *CyberMonday*).
- Mecanismos antifraude en última milla (doble verificación en depósito y validación presencial por PIN/OTP).

---

## 3. Vista Lógica

La Vista Lógica modela las entidades del dominio distribuidas en **dos contextos de persistencia desacoplados**: la base relacional maestra del Nodo Central en **PostgreSQL** y los almacenes locales aislados de cada tienda en **SQLite**.

### 3.1 Entidades del Nodo Central (PostgreSQL)

| Entidad | Responsabilidad Principal | Atributos Clave |
|---|---|---|
| **`TiendaRegistrada`** | Registro multi-tenant de e-commerce autorizados a operar con Enviali. | `id` (UUID PK), `nombre`, `rubro`, `slug` (UK), `base_url`, `api_key_hash`, `activa`, `created_at` |
| **`Usuario`** | Actores autenticados del sistema con control de acceso por rol (RBAC). | `id` (UUID PK), `email` (UK), `password_hash`, `rol` (`ADMIN \| TIENDA \| CHOFER \| COMPRADOR`), `tienda_id` (FK), `activo` |
| **`TarifaZona`** | Matriz tarifaria por región geográfica de destino. | `id` (PK), `zona_codigo` (`1`: Córdoba Capital, `2`: Interior / Gran Córdoba, `3`: Nacional), `nombre_zona`, `tarifa_base`, `multiplicador`, `precio_por_kg` |
| **`Dimensiones`** | Objeto de valor encargado del cálculo físico y volumétrico del bulto. | `largo_cm`, `ancho_cm`, `alto_cm`, `peso_real_kg`, métodos `calcular_peso_volumetrico()` y `peso_facturable()` |
| **`Envio`** | Agregado raíz del seguimiento logístico, seguridad OTP y control de concurrencia. | `id` (UUID PK), `tracking_code` (UK), `tienda_id` (FK), `orden_externa_id`, `zona_id` (FK), `chofer_id` (FK), `estado` (`CREADO`, `DESPACHADO_TIENDA`, `EN_TRANSITO`, `ENTREGADO`), `costo_total`, `otp_hash` (hash del PIN de 4 dígitos), **`version`** *(entero incremental para bloqueo optimista)*, `created_at`, `updated_at` |
| **`HistorialEstado`** | Auditoría cronológica e inmutable de cada transición de estado del envío. | `id` (UUID PK), `envio_id` (FK), `estado_anterior`, `estado_nuevo`, `actor_id` (FK), `actor_rol`, `observacion`, `timestamp` |

### 3.2 Entidades Aisladas por Tienda E-Commerce (SQLite)

Cada instancia (`tienda-1` Indumentaria y `tienda-2` Alimentos) mantiene su propio archivo SQLite sin compartir tablas ni conexiones con el Nodo Central ni con otras tiendas:

| Entidad | Responsabilidad Principal | Atributos Clave |
|---|---|---|
| **`Producto`** | Catálogo comercial propio de la tienda con dimensiones físicas para cotizar. | `id` (PK), `sku` (UK), `nombre`, `precio`, `largo_cm`, `ancho_cm`, `alto_cm`, `peso_kg`, `stock` |
| **`OrdenLocal`** | Registro comercial de la compra realizada en la tienda y su costo de envío asociado. | `id` (PK), `comprador_email`, `direccion_destino`, `zona_codigo`, `total_productos`, `costo_envio`, `tracking_code`, `estado_orden`, `created_at` |
| **`TrackingReplica`** | Réplica local desacoplada del estado del envío, alimentada por Redis Pub/Sub para eliminar el SPOF en consultas. | `tracking_code` (PK), `orden_local_id` (FK), `estado_actual`, `version_central`, `ultima_ubicacion`, `ultimo_evento_at`, `pendiente_reconciliacion`, `sincronizado_at` |

### 3.3 Diagrama de Clases (Modelo Lógico)

![Diagrama de Clases — Modelo Lógico de Enviali](./diagramas/modelo-logico.png)

> **Fuente Mermaid editable:** [modelo-logico.mmd](./diagramas/modelo-logico.mmd)

---

## 4. Vista de Desarrollo

### 4.1 Estructura Modular 100% Python ($0)

Toda la solución sigue un enfoque **Python-first** y de **costo cero ($0)**, organizando los módulos de acuerdo con sus responsabilidades distribuidas:

```text
enviali/
├── portal_web/                 # Frontend público desplegado en Vercel Hobby (*.vercel.app)
│   ├── app.py                  # FastAPI SSR + enrutamiento hacia Central / Tiendas (failover)
│   ├── templates/              # Plantillas Jinja2 + CSS por CDN + HTMX/JS mínimo
│   └── clients/                # Clientes HTTPX hacia Cloudflare Tunnel / Gateway y réplicas
├── services/
│   ├── central/                # Nodo Central Enviali (FastAPI + SQLAlchemy + PostgreSQL)
│   │   ├── routers/            # Endpoints REST: tarifas, envios, auth (JWT/OTP), health
│   │   ├── domain/             # Motor tarifario volumétrico/zonal, control optimista, hashes OTP
│   │   ├── models/             # Modelos ORM PostgreSQL y esquemas Pydantic v2 (OpenAPI)
│   │   └── events/             # Publicador Redis Pub/Sub y consumidor/registro TTL
│   └── ecommerce/              # Código base parametrizable para tienda-1 y tienda-2
│       ├── routers/            # Catálogo, checkout, /replica/tracking/{code} (failover)
│       ├── models/             # Modelos ORM SQLite aislado (Producto, OrdenLocal, TrackingReplica)
│       ├── clients/            # Cliente REST con Retry + Circuit Breaker (M6) hacia Gateway
│       └── worker/             # Suscriptor asíncrono a Redis Pub/Sub + reconciliación
├── infra/
│   ├── docker-compose.yml      # Orquestación completa sobre red enviali-net (desde M2)
│   ├── nginx/                  # API Gateway (M4), TLS autofirmado (M5), Balanceador (M6)
│   ├── dockerfiles/            # Imágenes Python 3.12-slim independientes por nodo
│   └── load_tests/             # Pruebas de estrés con Locust (M6)
└── docs/
    ├── entrega-0/              # Plan de proyecto (v0-plan-proyecto)
    └── entrega-1/              # Informe de arquitectura 4+1 y diagramas (v1-arquitectura)
```

### 4.2 Stack Tecnológico Elegido

| Capa / Función | Tecnología ($0 / Open Source) | Justificación Arquitectónica |
|---|---|---|
| **Lenguaje y Framework API** | **Python 3.12+ · FastAPI · Uvicorn** | Tipado estricto, asincronía nativa (`asyncio`), alto rendimiento y generación automática de contratos **OpenAPI / Swagger**. |
| **Portal Web Público** | **FastAPI + Jinja2 + CSS CDN + HTMX/JS mínimo** | Mantiene el stack unificado 100% Python sin frameworks JS pesados ni builds complejos; despliegue inmediato en **Vercel Hobby**. |
| **Validación y Persistencia** | **Pydantic v2 · SQLAlchemy 2.x · PostgreSQL · SQLite** | Contratos de entrada/salida validados; integridad ACID en Central (PostgreSQL) y aislamiento autónomo sin dependencias externas en tiendas (SQLite). |
| **Mensajería, Registry y Caché** | **Redis** | Resuelve tres capacidades clave en un único servicio liviano: **Pub/Sub** (M3), **Service Registry con TTL** (M4) y **Caché de cotizaciones** (M6). |
| **Gateway, Balanceo y TLS** | **Nginx · Docker Compose (`enviali-net`)** | Unifica rutas externas, aplica **HTTPS/TLS autofirmado** en entorno local (M5) y balancea réplicas (`--scale central=3`) en M6. |
| **Seguridad y Resiliencia** | **PyJWT · Passlib/bcrypt · HTTPX · Tenacity / CircuitBreaker** | Autenticación stateless por roles, hash seguro de OTP/PIN y tolerancia a fallos inter-nodos. |
| **Exposición Pública y Pruebas** | **Cloudflare Tunnel (`cloudflared`) · Locust** | Expone por HTTPS el clúster Docker local hacia Vercel sin VPS ni dominio pago; valida escalabilidad con pruebas de carga en Python. |

### 4.3 Flujo de Trabajo y Gobernanza en GitHub (GitHub Flow)

El equipo trabaja estrictamente bajo **GitHub Flow**:
- **Rama principal protegida (`main`):** prohíbe commits directos; toda incorporación se realiza mediante **Pull Request** con al menos **1 aprobación cruzada** del otro integrante.
- **Ramas efímeras de trabajo:** nomenclatura `feature/m<modulo>-<descripcion>` vinculadas a su Issue correspondiente en GitHub Projects.
- **Rotación Lead / Reviewer por módulo:**
  - **M1 (Arquitectura), M3 (Comunicación), M5 (Seguridad):** Lead *Guillermo Gabriel Gimenez (`179794`)* · Reviewer *Mateo Agustin Gomes (`177320`)*.
  - **M2 (Infraestructura), M4 (Middleware), M6 (Escalabilidad):** Lead *Mateo Agustin Gomes (`177320`)* · Reviewer *Guillermo Gabriel Gimenez (`179794`)*.
- **Versionado oficial por hito (Tags ASCII):** `v0-plan-proyecto`, `v1-arquitectura`, `v2-infraestructura`, `v3-comunicacion`, `v4-middleware`, `v5-seguridad`, `v6-final`.

---

## 5. Vista de Procesos

La Vista de Procesos describe la interacción en tiempo de ejecución entre servicios, el desacoplamiento entre flujos síncronos y asíncronos y la estrategia formal de resolución de concurrencia.

### 5.1 Canal Síncrono (REST sobre HTTP/HTTPS)
Se utiliza exclusivamente en operaciones transaccionales donde el usuario o la tienda necesitan confirmación inmediata:
1. **Cotización volumétrica y zonal (`POST /api/v1/cotizar`):** el e-commerce invoca al API Gateway (`nginx`), que enruta a `central`. Central calcula el peso volumétrico `(L × A × H) / 5000`, determina `peso_facturable = max(peso_real, peso_volumetrico)` y aplica la tarifa base más el multiplicador de zona (Zona 1: Córdoba Capital, Zona 2: Interior / Gran Córdoba, Zona 3: Nacional).
2. **Alta de envío (`POST /api/v1/envios`):** una vez confirmada la compra en `OrdenLocal`, la tienda solicita a Central la emisión del `tracking_code` y la generación del PIN OTP de 4 dígitos (`otp_hash` guardado en PostgreSQL).
3. **Mutaciones operativas de estado (`PATCH /api/v1/envios/{id}/estado`, `POST /api/v1/envios/{id}/entregar`):** invocadas por la tienda (despacho) o por el chofer/operador (escaneo en depósito y entrega con PIN).

### 5.2 Canal Asíncrono (Redis Pub/Sub)
Para evitar acoplamiento temporal y evitar que `central` quede bloqueado esperando que todas las tiendas respondan vía HTTP ante cada evento logístico:
- Al confirmarse una creación o transición de estado en PostgreSQL, `central` ejecuta `PUBLISH` sobre el canal **Redis Pub/Sub** (`enviali.envios.eventos`) enviando el payload `{tracking_code, tienda_id, estado, version, ultima_ubicacion, timestamp}`.
- Cada contenedor `tienda-1` y `tienda-2` ejecuta un **worker asíncrono suscriptor** en segundo plano que filtra los eventos propios de su `tienda_id` y actualiza de forma idempotente su tabla local `TrackingReplica` en SQLite (solo si `evento.version > replica.version_central`).

### 5.3 Caso de Concurrencia Resuelto: Control Optimista mediante Columna `version`

**Problema concurrente:** dos actores intentan modificar el estado del mismo envío de forma simultánea —por ejemplo, un **doble escaneo rápido en depósito** por dos operarios, o un **chofer confirmando entrega** en el mismo instante en que un **administrador corrige el estado** en Central. Sin control de concurrencia, ocurriría una condición de carrera (*lost update*) o una transición de estado inválida.

**Solución elegida (Optimistic Concurrency Control):**  
Se evita bloquear filas con `SELECT ... FOR UPDATE` prolongados entre peticiones HTTP distribuidas. En su lugar, la tabla `envios` en PostgreSQL incorpora la columna entera `version` (inicializada en `1` al crear el envío). Todo endpoint de actualización exige recibir la `version` previamente leída por el cliente (`version_esperada`) y ejecuta una sentencia atómica condicional:

```sql
UPDATE envios
SET estado = :nuevo,
    version = version + 1,
    updated_at = NOW()
WHERE id = :id
  AND version = :v_esperada;
```

- **Si `rowcount == 1`:** la actualización es válida y exclusiva; se confirma la transacción en PostgreSQL, se inserta el registro en `HistorialEstado` y se publica el evento con `version + 1` en Redis Pub/Sub.
- **Si `rowcount == 0`:** otra transacción concurrente ya modificó el envío e incrementó `version`. El Nodo Central aborta la operación sin sobrescribir datos y responde **`HTTP 409 Conflict`**, indicando la necesidad de **re-leer** el recurso actual (`estado` y `version` vigentes) antes de decidir si corresponde reintentar.

---

## 6. Vista Física

### 6.1 Topología de Despliegue $0 (Vercel + Cloudflare Tunnel + Docker Compose)

La arquitectura física separa la capa pública de acceso gratuito de los nodos distribuidos de cómputo y datos ejecutados en contenedores:

1. **Capa Pública Gratuita (`https://enviali.vercel.app`):**
   - El **Portal Web Enviali** (FastAPI + Jinja2 + CSS CDN + HTMX/JS mínimo) se despliega en **Vercel Hobby** (`*.vercel.app`), brindando acceso HTTPS público para compradores y choferes sin costo ni dominio pago.
   - Para alcanzar los contenedores locales durante demostraciones distribuidas, el tráfico API atraviesa **Cloudflare Tunnel (`cloudflared`)**, estableciendo un túnel HTTPS saliente cifrado sin contratar VPS ni abrir puertos del router.
2. **Red Privada de Contenedores (`Docker Compose` · red bridge `enviali-net`):**
   - **`nginx` (API Gateway / TLS / Balanceador):** único punto de entrada unificado hacia los servicios internos.
   - **`central` + `postgres`:** instancia(s) FastAPI del Nodo Central conectadas al volumen persistente de PostgreSQL.
   - **`redis`:** broker Pub/Sub, almacén del Service Registry con expiración TTL y caché distribuida.
   - **`tienda-1` (Indumentaria) + SQLite:** contenedor FastAPI independiente con su archivo SQLite en volumen propio.
   - **`tienda-2` (Alimentos) + SQLite:** contenedor FastAPI independiente con su archivo SQLite en volumen propio.

### 6.2 Evolución Progresiva en Módulos M4, M5 y M6

| Módulo / Tag | Capacidades Físicas y de Middleware Incorporadas |
|---|---|
| **M2 (`v2-infraestructura`) – M3 (`v3-comunicacion`)** | Aislamiento en contenedores Docker sobre `enviali-net`, PostgreSQL + SQLite separados, canal REST síncrono, Redis Pub/Sub y control optimista `version`. |
| **M4 (`v4-middleware`)** | **Nginx** como API Gateway unificado, **Service Registry** en Redis mediante heartbeats con **TTL** para descubrimiento de nodos y contratos OpenAPI/Swagger publicados. |
| **M5 (`v5-seguridad`)** | Autenticación **JWT** por roles (`TIENDA`, `CHOFER`, `ADMIN`), verificación **OTP/PIN** de 4 dígitos con hash en BD, terminación **HTTPS/TLS con certificados autofirmados** en Nginx (complementada por TLS extremo a extremo en `cloudflared` y Vercel) y validación formal del **failover directo a SQLite** ante caída de Central. |
| **M6 (`v6-final`)** | **Circuit Breaker** en clientes inter-nodos para evitar fallas en cascada, **Retry con backoff exponencial + Caché de cotizaciones en Redis** como segundo patrón distribuido, y **escalado horizontal del Nodo Central (`docker compose up --scale central=3`)** con balanceo round-robin en Nginx validado bajo pruebas de estrés con **Locust**. |

### 6.3 Diagrama de Topología Física

![Topología Física de Despliegue $0 — Enviali](./diagramas/topologia-fisica.png)

> **Fuente Mermaid editable:** [topologia-fisica.mmd](./diagramas/topologia-fisica.mmd)

---

## 7. Escenarios (+1) Atravesando las 4 Vistas

Siguiendo el Modelo 4+1 de Kruchten, se documentan dos escenarios críticos de punta a punta y su trazabilidad explícita sobre las cuatro vistas anteriores.

### 7.1 Escenario A — Flujo Completo con Doble Check en Depósito y Entrega Validada por OTP/PIN

1. **Compra y cotización volumétrica/zonal:** Un comprador ingresa al portal (`https://enviali.vercel.app`), selecciona indumentaria en `tienda-1` e indica destino en una de las tres zonas tarifarias (**Zona 1:** Córdoba Capital, **Zona 2:** Interior / Gran Córdoba, **Zona 3:** Nacional). `tienda-1` solicita vía Nginx a `central` el cálculo sobre dimensiones `(L × A × H) / 5000` vs. peso real, tomando el mayor valor (`peso_facturable = max(peso_real, peso_volumetrico)`) y aplicando el multiplicador de zona.
2. **Creación de envío y generación de PIN:** Confirmado el pago local en `OrdenLocal` (SQLite), `tienda-1` invoca `POST /api/v1/envios`. Central crea `Envio` (`estado = CREADO`, `version = 1`), genera un PIN de 4 dígitos almacenando su hash en `otp_hash`, registra el evento inicial en `HistorialEstado` y publica en Redis Pub/Sub para que el worker de `tienda-1` cree `TrackingReplica`.
3. **Doble check en depósito y control de concurrencia:** `tienda-1` marca el despacho saliente (`DESPACHADO_TIENDA`, `version = 1 -> 2`). Al arribar al depósito logístico, el chofer/operador escanea el paquete (`EN_TRANSITO`, `version_esperada = 2`). Central ejecuta el `UPDATE ... WHERE id = :id AND version = 2`. Si otro operador escaneó milisegundos antes (`rowcount == 0`), Central devuelve **`HTTP 409 Conflict`** evitando inconsistencias; si no hay conflicto, pasa a `EN_TRANSITO` (`version = 3`) y replica vía Redis Pub/Sub hacia `tienda-1`.
4. **Entrega en destino con OTP/PIN:** En domicilio, el comprador dicta su PIN de 4 dígitos al chofer. El chofer lo envía junto con `version = 3`; Central valida contra `otp_hash`, transiciona atómicamente a `ENTREGADO` (`version = 4`), asienta la auditoría en `HistorialEstado` y notifica el estado final por Redis Pub/Sub a `TrackingReplica`.

### 7.2 Escenario B — Resiliencia y Failover sin SPOF ante Caída Abrupta del Nodo Central

1. **Falla abrupta de Central:** El contenedor `central` se detiene repentinamente (simulando caída de proceso o partición de red).
2. **Consulta de tracking sin interrupción:** Un comprador consulta el estado de su envío en `https://enviali.vercel.app`. Al detectar error `502`/`503` o timeout en la ruta hacia Central (y apertura de Circuit Breaker en M6), el Portal Web redirige la lectura de inmediato hacia el endpoint local `/replica/tracking/{tracking_code}` de `tienda-1` a través de `cloudflared` / Gateway.
3. **Respuesta desde SQLite local:** `tienda-1` consulta su tabla `TrackingReplica` en SQLite y responde `HTTP 200 OK` con el último estado replicado, marca temporal e indicador transparente de modo contingencia. El comprador visualiza su envío sin caída del servicio (**cero SPOF**).
4. **Recuperación y reconciliación:** Cuando `central` vuelve a estar en línea, el sistema reconcilia los eventos pendientes (`pendiente_reconciliacion`) y republica los estados actualizados vía Redis Pub/Sub, restableciendo la consistencia eventual entre PostgreSQL y las réplicas SQLite de `tienda-1` y `tienda-2`.

### 7.3 Trazabilidad de los Escenarios sobre las 4 Vistas

| Escenario | Vista Lógica | Vista de Desarrollo | Vista de Procesos | Vista Física |
|---|---|---|---|---|
| **Escenario A** *(Flujo completo + doble check + OTP/PIN)* | Utiliza `Producto`, `OrdenLocal`, `TarifaZona`, `Dimensiones`, `Envio` (`version`, `otp_hash`), `HistorialEstado` y `TrackingReplica`. | Involucra `portal_web/`, `services/ecommerce/` y `services/central/` (routers, domain, ORM, publisher/worker). | Combina REST síncrono (cotizar, crear, entregar), control optimista `version` (`409 Conflict`) y difusión asíncrona Redis Pub/Sub. | Atraviesa Navegador -> Vercel Hobby -> `cloudflared` -> Nginx -> `central` + PostgreSQL -> `redis` -> `tienda-1` + SQLite. |
| **Escenario B** *(Failover sin SPOF + reconciliación)* | Lee `TrackingReplica` en SQLite durante la caída y sincroniza `version_central` / `pendiente_reconciliacion` contra `Envio` al recuperarse. | Activa el cliente con fallback/Circuit Breaker en `portal_web/` y el router `/replica/tracking` + worker de reconciliación en `services/ecommerce/`. | Conmuta lectura de Central a réplica local ante timeout/`503` y ejecuta resincronización asíncrona por Redis Pub/Sub al recuperarse Central. | Evita el SPOF aislando el corte dentro de `central`/`postgres`, manteniendo vivo el camino Navegador -> Vercel -> `cloudflared` -> `tienda-1` (SQLite) en `enviali-net`. |

### 7.4 Diagrama de Secuencia — Escenarios A y B

![Diagrama de Secuencia — Escenarios A y B de Enviali](./diagramas/secuencia-escenarios.png)

> **Fuente Mermaid editable:** [secuencia-escenarios.mmd](./diagramas/secuencia-escenarios.mmd)

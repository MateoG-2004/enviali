# Entrega 0: Plan de Proyecto — Enviali

**Introducción — Definición del proyecto**

El objetivo de esta entrega es definir la idea general del proyecto considerando los módulos que luego deberán ser cumplidos y certificados.

> **Actualización:** En caso de que se hagan modificaciones se deberán actualizar en todas las entregas.

---

## Datos Generales

- **Grupo N°:** `10`
- **Tag / Release de esta entrega:** `v0-plan-proyecto`
- **Fecha de entrega:** `07/09/2026 (Actualizado: 23/11/2026)`

---

## Proyecto

- **Área:** Logística y tracking de envíos
- **Empresa o entidad asociada:** Enviali S.R.L.
- **Título:** Enviali - Plataforma de Logística y Tracking de Envíos
- **Breve descripción:** El proyecto consiste en una plataforma distribuida integral (`$0`, *Python-first*) para centralizar el cálculo de tarifas de envío según peso volumétrico y regiones, facilitando la administración e integración con múltiples e-commerce mediante un portal web público en FastAPI/Jinja2 (Vercel Hobby) y nodos contenerizados (PostgreSQL central y SQLite aislado por tienda). La arquitectura contempla la replicación local de datos para mantener operativo el seguimiento ante fallas en el nodo central, utilizando comunicación asíncrona basada en eventos (Redis Pub/Sub). Asimismo, se incorpora la validación cruzada de despachos mediante confirmación en depósito y un mecanismo de verificación por OTP/PIN de 4 dígitos al momento de la entrega al destinatario.
- **Dominio / Portal Público:** [https://enviali.vercel.app](https://enviali.vercel.app) (`*.vercel.app`, desplegado gratuitamente en Vercel Hobby)
- **Repositorio oficial:** [https://github.com/MateoG-2004/enviali](https://github.com/MateoG-2004/enviali)
- **Tablero Scrum (GitHub Projects):** [https://github.com/users/MateoG-2004/projects/1](https://github.com/users/MateoG-2004/projects/1)

---

## Infografía

El siguiente diagrama detalla la topología física y lógica de los nodos, componentes, almacenes de datos y flujos de comunicación síncronos y asíncronos del sistema.

![Topología Física y Lógica — Enviali](./diagramas/topologia-fisica.png)

---

## Descripción del Sistema

### 1. Justificación y planteamiento del problema distribuido

En los escenarios actuales de comercio electrónico, centralizar los servicios de logística en un único esquema monolítico genera un punto único de falla (*Single Point of Failure - SPOF*). Ante interrupciones o indisponibilidad en el servidor principal, las plataformas de venta se paralizan y los usuarios quedan imposibilitados de verificar la ubicación de sus pedidos.

**Relevancia en el mercado laboral:** Enmarcada en la **Temática #9 (Logística y tracking de envíos)**, la problemática abordada refleja desafíos reales y cotidianos en plataformas de comercio electrónico y operadores de última milla como **Mercado Envíos**, **Andreani** y couriers regionales. La industria demanda arquitecturas distribuidas capaces de calcular tarifas volumétricas y zonales en tiempo real, absorber picos de demanda (*Hot Sale*, *CyberMonday*) sin puntos únicos de falla mediante replicación orientada a eventos, sostener APIs desacopladas con contratos OpenAPI y garantizar trazabilidad antifraude en la entrega final con doble check en depósito y validación OTP/PIN.

**Enviali** aborda dicha problemática mediante un diseño distribuido alineado con los requerimientos de la asignatura:

1. **Diversidad de nodos independientes:** Infraestructura central de operaciones, servidores autónomos para e-commerce externos, portal web público y choferes/operadores.
2. **Dominios de falla aislados y resiliencia:** Cada e-commerce mantiene una base **SQLite aislada por contenedor** con una réplica local del estado de sus despachos. De ocurrir una caída en el Nodo Central de Enviali, las tiendas mantienen sus servicios operativos y el Portal Web enruta las consultas hacia esas réplicas sin interrupción (cero SPOF).
3. **Transparencia Operativa:** La interacción para compradores y choferes es directa desde el Portal Web público ([https://enviali.vercel.app](https://enviali.vercel.app)), ocultando la complejidad del clúster de contenedores encargado de la tarificación, mensajería y seguimiento.

### 2. Componentes y subsistemas

**Portal Web Público ([https://enviali.vercel.app](https://enviali.vercel.app) — Vercel Hobby):**
- **Interfaz web unificada (`FastAPI + Jinja2 + CSS por CDN + HTMX/JS mínimo`):** Desplegada de forma gratuita en **Vercel Hobby** (`*.vercel.app`), mantiene el stack 100% Python sin frameworks JS pesados ni dominio pago.
- **Exposición pública y failover (`$0`):** Conecta con los contenedores locales mediante **Cloudflare Tunnel (`cloudflared`, gratis con HTTPS)** para demos públicas; enruta cotizaciones y despachos hacia el Nodo Central y deriva consultas de tracking directamente a las réplicas SQLite si Central cae.

**Nodo Central Enviali (servicio `central` en red `enviali-net`, expuesto vía Nginx / Cloudflare Tunnel):**
- **API Gateway y Balanceador (Nginx):** Punto de entrada unificado y proxy inverso en M4; terminación **HTTPS/TLS con certificados autofirmados** entre contenedores locales en M5 (complementando el HTTPS público de Vercel y Cloudflare); balanceo de carga para escalado horizontal (`docker compose up --scale central=3`) en M6.
- **Servicio Central y Módulo Tarifario (Python FastAPI):** Endpoints REST (OpenAPI/Swagger) para cálculo de peso volumétrico (`(Largo × Ancho × Alto) / 5000`) frente a peso real tomando el mayor valor, multiplicadores por región (**Zona 1:** Córdoba Capital, **Zona 2:** Interior/Gran Córdoba, **Zona 3:** Nacional), control optimista por columna `version` (`HTTP 409`), autenticación JWT y validación OTP/PIN.
- **Almacén de datos central (`PostgreSQL`):** Base relacional maestra en contenedor propio con tiendas registradas, usuarios por rol, tarifas zonales, envíos (`otp_hash`, `version`) y bitácora inmutable de historial de estados.
- **Gestor de mensajería y Service Registry (`Redis`):** Distribuye eventos vía **Redis Pub/Sub** ante cada cambio de estado, aloja el registro dinámico de servicios con TTL (M4) y provee caché de cotizaciones (M6).

**Nodos e-commerce integrados (Tienda 1 - Indumentaria / Tienda 2 - Alimentos):**
- **Contenedores autónomos con SQLite aislado:** Aplicaciones FastAPI dedicadas (`tienda-1` y `tienda-2`), cada una con su propia base de datos **SQLite aislada por contenedor** para catálogo (`Producto`) y compras (`OrdenLocal`).
- **Réplica local anti-SPOF:** Worker suscriptor de Redis Pub/Sub que mantiene actualizada la tabla `TrackingReplica` en SQLite (código de seguimiento, estado actual, versión y marca de tiempo) para responder consultas directas ante caídas de Central.

**Nodos de transporte (Choferes y Operadores de Depósito):**
- Interfaz operativa web integrada en el Portal Web Enviali (`FastAPI + Jinja2 + HTMX`, rol `CHOFER` con JWT) encargada de confirmar el ingreso físico de la carga en depósito y validar la entrega en destino con el PIN de 4 dígitos.

### 3. Mecanismo de validación cruzada para despachos

Con el fin de asegurar la integridad durante el traslado y evitar registros imprecisos:
- **Etapa de origen (Depósito):** El e-commerce emite la notificación de despacho; el chofer u operador confirma la recepción física mediante escaneo en la interfaz operativa del portal web para actualizar el estado a *En Tránsito*.
- **Etapa de recepción (Entrega):** Se facilita un código OTP/PIN de 4 dígitos al comprador. Al momento de la entrega, el transportista ingresa esta clave en el sistema para validar la operación y asentar el estado *Entregado*.

### 4. Estructura y Vistas del Modelo 4+1 de Kruchten

- **Vista Lógica:** Separación en dos contextos de persistencia desacoplados: base relacional maestra **PostgreSQL** en el Nodo Central (`TiendaRegistrada`, `Usuario`, `TarifaZona`, `Dimensiones`, `Envio`, `HistorialEstado`) y base **SQLite aislada por contenedor** en Tienda 1 y Tienda 2 (`Producto`, `OrdenLocal`, `TrackingReplica`).
- **Vista de Procesos:** Flujo síncrono REST para cotización, alta y entrega; replicación asíncrona mediante **Redis Pub/Sub**; resolución de accesos concurrentes mediante control optimista por columna `version` (`HTTP 409 Conflict`); y patrones de resiliencia **Circuit Breaker** más **Retry con backoff exponencial / Caché Redis** en M6.
- **Vista de Desarrollo:** Código modular 100% Python (`portal_web/`, `services/central/`, `services/ecommerce/`, `infra/`): backend con FastAPI, SQLAlchemy, Pydantic y Redis documentado bajo OpenAPI/Swagger; portal web público con **FastAPI + Jinja2 + CSS por CDN + HTMX/JS mínimo**; y control de versiones bajo **GitHub Flow** (`main` protegida + `feature/mX-descripcion` + PR cruzado).
- **Vista Física / Despliegue:** Stack 100% gratuito (`$0`): **Portal Web en Vercel Hobby (`*.vercel.app`)** + exposición de demos públicas vía **Cloudflare Tunnel (`cloudflared`, gratis)** + contenedores orquestados con **Docker Compose** sobre la red `enviali-net` (Nginx API Gateway con TLS autofirmado en M5 y escalado horizontal `--scale central=3` en M6, Nodo Central + PostgreSQL, Redis, Tienda 1 + SQLite y Tienda 2 + SQLite).
- **Vista de Escenarios (+1):** Escenario A (cotización volumétrica/zonal, alta de envío, doble check en depósito y entrega validada con OTP/PIN de 4 dígitos) y Escenario B (failover directo a réplica SQLite local ante caída del Nodo Central sin SPOF y reconciliación posterior).

---

## Planificación

![Cronograma Gantt de 15 Semanas — Enviali](./diagramas/cronograma-gantt.png)

| Semana | Módulo / Hito | Alcance y Subpartes del Sistema | Entregable Clave |
|---|---|---|---|
| **Sem 1 - 2** | **Módulo 1** | Sem 1: Plan de proyecto, justificación laboral (Temática #9) y setup GitHub Flow en GitHub Projects. Sem 2: Propuesta de arquitectura bajo Modelo 4+1 de Kruchten (sin código de aplicación). | **Entrega 0: Plan de Proyecto** (`v0-plan-proyecto`)<br>**Entrega 1: Propuesta Arquitectura 4+1** (`v1-arquitectura`) |
| **Sem 3 - 4** | **Módulo 2** | Contenedores Docker autónomos sobre red `enviali-net`: Nodo Central (FastAPI + PostgreSQL), Tienda 1 y Tienda 2 (FastAPI + SQLite aislado por contenedor), y Portal Web (FastAPI + Jinja2 + CSS CDN + HTMX) en Vercel Hobby (`*.vercel.app`). | **Entrega 2: Infraestructura** (`v2-infraestructura`) |
| **Sem 5 - 7** | **Módulo 3** | Canal síncrono REST para cotización volumétrica/zonal y alta de envíos; canal asíncrono con Redis Pub/Sub para replicar estados en SQLite; control optimista de concurrencia por columna `version` (`HTTP 409`). | **Entrega 3: Comunicación** (`v3-comunicacion`) |
| **Sem 8 - 10** | **Módulo 4** | Formalización de contratos vía OpenAPI/Swagger, incorporación de Nginx como API Gateway unificado y Service Registry dinámico con TTL en Redis para localización de nodos. | **Entrega 4: Middleware** (`v4-middleware`) |
| **Sem 11 - 13** | **Módulo 5** | Autenticación JWT por roles, validación OTP/PIN de 4 dígitos, cifrado **HTTPS/TLS** (Vercel/Cloudflare público + Nginx con certificados autofirmados locales), failover sin SPOF a réplicas SQLite e informe de amenazas. | **Entrega 5: Seguridad** (`v5-seguridad`) |
| **Sem 14 - 15** | **Módulo 6 & Final** | Circuit Breaker + 2° patrón distribuido (Retry con backoff exponencial / Caché Redis), prueba de escalado horizontal en Nginx (`docker compose up --scale central=3`), pruebas de carga con Locust, demo vía `cloudflared` y defensa final. | **Entrega 6 & Demo Final** (`v6-final`) |

---

## Actividades — Desglose Detallado de Épicas y Sprints

| Épica | Sprint | Objetivo del Sprint | Tareas Principales / Historias de Usuario |
|---|---|---|---|
| **Épica 1: Arquitectura y Diseño Base** | **Sprint 1** *(Sem 1-2)* | Definir plan de proyecto, repositorio GitHub Flow y propuesta de arquitectura 4+1 (sin código de aplicación). | • Configurar repositorio (`MateoG-2004/enviali`), Issues y tablero Scrum en GitHub Projects.<br>• Certificar Entrega 0: Plan del Proyecto (`v0-plan-proyecto`).<br>• Elaborar Entrega 1: Modelo 4+1 (PostgreSQL/SQLite) y topología `$0` (`v1-arquitectura`). |
| **Épica 2: Aislamiento de Infraestructura** | **Sprint 2** *(Sem 3-4)* | Ejecutar nodos desacoplados en contenedores Docker y publicar el portal web inicial (`v2-infraestructura`). | • Crear Dockerfile para Nodo Central Enviali (FastAPI + PostgreSQL).<br>• Crear Dockerfiles para Tienda 1 (Indumentaria) y Tienda 2 (Alimentos) con SQLite aislado por contenedor.<br>• Desplegar Portal Web (FastAPI + Jinja2 + CSS CDN + HTMX/JS mínimo) en Vercel Hobby (`*.vercel.app`).<br>• Orquestar `docker-compose.yml` en red `enviali-net` y validar aislamiento de datos. |
| **Épica 3: Protocolos de Comunicación** | **Sprint 3** *(Sem 5-7)* | Integrar canales síncronos y asíncronos con control formal de concurrencia (`v3-comunicacion`). | • Desarrollar endpoint REST de cotización por peso volumétrico y Zonas 1, 2 y 3.<br>• Levantar Redis y configurar canales Pub/Sub para eventos de estado.<br>• Implementar sincronización asíncrona hacia `TrackingReplica` en SQLite local de cada tienda.<br>• Resolver doble actualización concurrente mediante control optimista `version` (`HTTP 409`). |
| **Épica 4: Contratos y Middleware** | **Sprint 4** *(Sem 8-10)* | Formalizar interfaces públicas y desacoplar servicios mediante middleware (`v4-middleware`). | • Publicar esquemas OpenAPI/Swagger interactivos en todos los servicios.<br>• Configurar Nginx como API Gateway para enrutamiento unificado.<br>• Implementar Service Registry dinámico en Redis con TTL y healthchecks. |
| **Épica 5: Seguridad y Resiliencia** | **Sprint 5** *(Sem 11-13)* | Asegurar canales con HTTPS/TLS, JWT y OTP/PIN, y verificar failover sin SPOF (`v5-seguridad`). | • Proteger endpoints mediante JWT con roles (`TIENDA`, `CHOFER`, `ADMIN`) y doble check + OTP/PIN 4 dígitos.<br>• Habilitar HTTPS/TLS: público en Vercel Hobby/Cloudflare Tunnel y Nginx con certificados autofirmados locales.<br>• Simular caída abrupta de Central y validar tracking desde réplica SQLite local.<br>• Elaborar informe formal de análisis de amenazas y contingencias. |
| **Épica 6: Escalabilidad y Cierre** | **Sprint 6** *(Sem 14-15)* | Demostrar resiliencia multi-patrón, escalado horizontal y defensa oral (`v6-final`). | • Implementar Circuit Breaker + 2° patrón distribuido (Retry con backoff exponencial / Caché Redis de tarifas).<br>• Ejecutar prueba de escalado horizontal en Nginx (`docker compose up --scale central=3`).<br>• Ejecutar pruebas de estrés con Locust y exponer demo E2E vía `cloudflared`.<br>• Integrar la solución completa y preparar la defensa oral final. |

![WBS de Épicas y Entregables — Enviali](./diagramas/wbs-epicas.png)

---

## Participación: Plan de trabajo y organización del grupo

### Integrantes del grupo
1. **Guillermo Gabriel Gimenez** — Legajo: `179794`
2. **Mateo Agustin Gomes** — Legajo: `177320`

![Matriz de Participación y Flujo GitHub Flow — Enviali](./diagramas/matriz-participacion-git.png)

### Modalidad de trabajo y colaboración

El grupo adopta una estrategia **Full-Stack integral**, compartiendo la responsabilidad en el desarrollo de los componentes. Los miembros alternan sus funciones entre referente técnico (*Lead Developer*) y validador de código (*Code Reviewer*), asegurando una comprensión completa del sistema para la defensa de la entrega.

| Módulo / Épica | Responsable Principal | Revisor | Criterio de Validación |
|---|---|---|---|
| **Módulo 1: Arquitectura** | Guillermo Gabriel Gimenez | Mateo Agustin Gomes | Elaboración conjunta y validación de Entrega 0 (`v0-plan-proyecto`) y Entrega 1: Modelo 4+1 (`v1-arquitectura`). |
| **Módulo 2: Infraestructura** | Mateo Agustin Gomes | Guillermo Gabriel Gimenez | PR aprobado y verificación con `docker compose up`, PostgreSQL/SQLite aislados y portal Vercel (`v2-infraestructura`). |
| **Módulo 3: Comunicación** | Guillermo Gabriel Gimenez | Mateo Agustin Gomes | Pruebas sobre REST, Redis Pub/Sub hacia SQLite y control optimista `HTTP 409` (`v3-comunicacion`). |
| **Módulo 4: Middleware** | Mateo Agustin Gomes | Guillermo Gabriel Gimenez | Comprobación de contratos OpenAPI, Nginx API Gateway y Service Registry con TTL en Redis (`v4-middleware`). |
| **Módulo 5: Seguridad** | Guillermo Gabriel Gimenez | Mateo Agustin Gomes | Verificación de JWT, OTP/PIN, HTTPS/TLS (Vercel/Cloudflare + Nginx autofirmado) y failover sin SPOF (`v5-seguridad`). |
| **Módulo 6: Escalabilidad** | Mateo Agustin Gomes | Guillermo Gabriel Gimenez | Validación de Circuit Breaker, Retry/Caché Redis, `--scale central=3` con Nginx y métricas en Locust (`v6-final`). |

### Directrices de gestión en GitHub

- **Modelo de ramas y tags oficiales (GitHub Flow):** La rama principal `main` está protegida y resguarda las entregas certificadas con tags ASCII oficiales (`v0-plan-proyecto`, `v1-arquitectura`, `v2-infraestructura`, `v3-comunicacion`, `v4-middleware`, `v5-seguridad`, `v6-final`). Todas las tareas parten directamente de `main` en ramas efímeras bajo la nomenclatura `feature/mX-descripcion` (sin ramas intermedias).
- **Integración por pares (PR cruzado):** Se prohíben los pushes directos sobre `main`. Toda incorporación requiere un Pull Request vinculado a su Issue, con revisión cruzada y al menos 1 aprobación del otro integrante del equipo.
- **Administración de tareas y repositorio:** El código y la documentación se alojan en [https://github.com/MateoG-2004/enviali](https://github.com/MateoG-2004/enviali), y los requerimientos se registran como Issues en el tablero Scrum de GitHub Projects ([https://github.com/users/MateoG-2004/projects/1](https://github.com/users/MateoG-2004/projects/1)), asignados a cada Sprint.

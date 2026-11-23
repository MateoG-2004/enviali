---
marp: true
theme: default
size: 16:9
paginate: true
header: 'ENVIALI · ENTREGA 1 · ARQUITECTURA 4+1 (v1-arquitectura)'
footer: 'Grupo N° 10 · Guillermo Gabriel Gimenez (179794) & Mateo Agustin Gomes (177320) · github.com/MateoG-2004/enviali'
---

<style>
:root {
  --bg-canvas: #f8fafc;
  --bg-card: #ffffff;
  --ink-primary: #0f172a;
  --ink-body: #1e293b;
  --ink-muted: #475569;
  --border-soft: #cbd5e1;
  --accent-blue: #1d4ed8;
  --accent-sky: #0284c7;
  --accent-teal: #0f766e;
  --accent-indigo: #4338ca;
  --accent-amber: #d97706;
  --accent-red: #dc2626;
  --font-sans: 'Inter', 'Google Sans', 'Liberation Sans', sans-serif;
  --font-mono: 'IBM Plex Mono', 'Liberation Mono', monospace;
}

section {
  background-color: var(--bg-canvas);
  color: var(--ink-body);
  font-family: var(--font-sans);
  font-size: 15px;
  line-height: 1.4;
  padding: 44px 44px 40px 44px;
  box-sizing: border-box;
  border-top: 5px solid var(--accent-blue);
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
}

header {
  position: absolute;
  top: 13px;
  left: 44px;
  right: 44px;
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--accent-blue);
  text-transform: uppercase;
}

footer {
  position: absolute;
  bottom: 12px;
  left: 44px;
  right: 92px;
  font-size: 10.5px;
  color: var(--ink-muted);
  border-top: 1px solid #e2e8f0;
  padding-top: 5px;
}

section::after {
  position: absolute;
  bottom: 12px;
  right: 44px;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 700;
  color: var(--accent-blue);
}

h2 {
  font-size: 25px;
  font-weight: 800;
  color: var(--ink-primary);
  letter-spacing: -0.02em;
  margin: 0 0 14px 0;
  padding-bottom: 8px;
  border-bottom: 2px solid #e2e8f0;
  line-height: 1.15;
}

p {
  margin: 0 0 8px 0;
}

strong {
  color: var(--ink-primary);
  font-weight: 700;
}

code {
  font-family: var(--font-mono);
  font-variant-ligatures: none;
  font-feature-settings: "liga" 0, "calt" 0;
  font-size: 0.87em;
  background-color: #eff6ff;
  color: #1e3a8a;
  padding: 1px 5px;
  border-radius: 4px;
  border: 1px solid #dbeafe;
}

pre {
  background-color: #0f172a;
  color: #e2e8f0;
  font-family: var(--font-mono);
  font-variant-ligatures: none;
  font-feature-settings: "liga" 0, "calt" 0;
  font-size: 14px;
  line-height: 1.48;
  padding: 16px 18px;
  border-radius: 10px;
  border: 1px solid #1e293b;
  margin: 0;
  overflow: hidden;
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.08);
}

pre code {
  background: transparent !important;
  color: inherit !important;
  border: none !important;
  padding: 0 !important;
  font-size: 1em !important;
  line-height: inherit !important;
}

blockquote {
  background-color: #ffffff;
  border: 1px solid var(--border-soft);
  border-left: 5px solid var(--accent-blue);
  border-radius: 9px;
  padding: 12px 16px;
  margin: 0;
  color: var(--ink-body);
  font-size: 13.8px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
}

blockquote p {
  margin: 0 0 5px 0;
}

blockquote p:last-child {
  margin-bottom: 0;
}

table {
  display: table !important;
  width: 100% !important;
  table-layout: auto;
  border-collapse: collapse;
  font-size: 12.5px;
  background: var(--bg-card);
  border: 1px solid var(--border-soft);
  margin: 0;
}

th {
  background-color: #1e3a8a;
  color: #ffffff;
  font-weight: 700;
  text-align: left;
  padding: 7px 11px;
  border: 1px solid #1e40af;
}

td {
  padding: 6px 11px;
  border: 1px solid #e2e8f0;
  color: var(--ink-body);
  vertical-align: middle;
}

tr:nth-child(even) td {
  background-color: #f8fafc;
}

/* ==================== SLIDE 1: PORTADA ==================== */
section.lead {
  background: linear-gradient(135deg, #0b1220 0%, #172554 58%, #1e3a8a 100%);
  color: #e2e8f0;
  border-top: 6px solid #38bdf8;
  padding: 54px 58px;
  justify-content: center;
}

section.lead header,
section.lead footer,
section.lead::after {
  display: none;
}

section.lead > p:first-of-type {
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.12em;
  color: #38bdf8;
  text-transform: uppercase;
  margin-bottom: 12px;
}

section.lead h1 {
  font-size: 64px;
  font-weight: 900;
  color: #ffffff;
  letter-spacing: -0.03em;
  line-height: 1.04;
  margin: 0 0 12px 0;
}

section.lead h3 {
  font-size: 24px;
  font-weight: 500;
  color: #cbd5e1;
  margin: 0 0 26px 0;
  line-height: 1.3;
}

section.lead blockquote {
  background: rgba(15, 23, 42, 0.58);
  border: 1px solid rgba(56, 189, 248, 0.45);
  border-left: 5px solid #38bdf8;
  color: #f8fafc;
  font-size: 16px;
  padding: 13px 18px;
  margin-bottom: 26px;
}

section.lead blockquote strong {
  color: #38bdf8;
}

section.lead blockquote code {
  background: rgba(56, 189, 248, 0.16);
  color: #7dd3fc;
  border-color: rgba(56, 189, 248, 0.35);
}

section.lead > ul {
  display: grid;
  grid-template-columns: 1.15fr 0.85fr;
  gap: 18px;
  list-style: none;
  padding: 0;
  margin: 0;
}

section.lead > ul > li {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(148, 163, 184, 0.25);
  border-radius: 10px;
  padding: 15px 18px;
  color: #e2e8f0;
  font-size: 14px;
}

section.lead > ul > li strong {
  color: #38bdf8;
  font-size: 15px;
}

section.lead > ul > li code {
  background: rgba(15, 23, 42, 0.7);
  color: #93c5fd;
  border-color: rgba(148, 163, 184, 0.3);
}

section.lead > ul > li ul {
  margin: 8px 0 0 0;
  padding-left: 18px;
}

section.lead > ul > li li {
  margin-bottom: 6px;
  font-size: 13.8px;
}

/* ==================== SHARED CARD GRIDS ==================== */
section.grid-2 > ul,
section.stack-3 > ul,
section.diagram-bottom > ul,
section.proc-split > ul,
section.diagram-top > ul,
section.steps-flow > ul {
  display: grid;
  gap: 14px;
  list-style: none;
  padding: 0;
  margin: 0;
}

section.grid-2 > ul > li,
section.stack-3 > ul > li,
section.diagram-bottom > ul > li,
section.code-split > ul > li,
section.proc-split > ul > li,
section.diagram-top > ul > li,
section.steps-flow > ul > li,
section.split-seq > ul > li {
  background: var(--bg-card);
  border: 1px solid var(--border-soft);
  border-top: 4px solid var(--accent-blue);
  border-radius: 10px;
  padding: 13px 15px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
}

section.grid-2 > ul > li:nth-child(2),
section.stack-3 > ul > li:nth-child(2),
section.diagram-bottom > ul > li:nth-child(2),
section.proc-split > ul > li:nth-child(2),
section.diagram-top > ul > li:nth-child(2),
section.steps-flow > ul > li:nth-child(2) {
  border-top-color: var(--accent-teal);
}

section.grid-2 > ul > li:nth-child(3),
section.stack-3 > ul > li:nth-child(3),
section.diagram-top > ul > li:nth-child(3),
section.steps-flow > ul > li:nth-child(3) {
  border-top-color: var(--accent-amber);
}

section.grid-2 > ul > li:nth-child(4),
section.diagram-top > ul > li:nth-child(4),
section.steps-flow > ul > li:nth-child(4) {
  border-top-color: var(--accent-indigo);
}

section li > ul {
  margin: 7px 0 0 0;
  padding-left: 17px;
  list-style-type: disc;
}

section li > ul > li {
  margin-bottom: 5px;
  font-size: 13.8px;
  line-height: 1.38;
}

section li > ul > li:last-child {
  margin-bottom: 0;
}

/* ==================== SLIDE 2: GRID 2x2 ==================== */
section.grid-2 > ul {
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  flex: 1;
}

section.grid-2 > ul > li {
  padding: 16px 18px;
  font-size: 15px;
}

section.grid-2 li > ul > li {
  font-size: 14.2px;
  margin-bottom: 7px;
}

/* ==================== SLIDE 3: STACK 3-COL + TABLE ==================== */
section.stack-3 {
  justify-content: space-between;
}

section.stack-3 > ul {
  grid-template-columns: repeat(3, 1fr);
  flex: 1;
  margin-bottom: 14px;
}

section.stack-3 > ul > li {
  padding: 15px 16px;
}

section.stack-3 li > ul > li {
  font-size: 13.8px;
  margin-bottom: 7px;
}

section.stack-3 table {
  font-size: 12.8px;
}

/* ==================== SLIDE 4: VISTA LOGICA ==================== */
section.diagram-bottom {
  justify-content: space-between;
}

section.diagram-bottom > ul {
  grid-template-columns: 1fr 1fr;
  margin-bottom: 10px;
}

section.diagram-bottom > ul > li {
  padding: 11px 15px;
}

section.diagram-bottom li > ul > li {
  font-size: 13.2px;
  margin-bottom: 4px;
}

section.diagram-bottom > p:last-of-type {
  background: #ffffff;
  border: 1px solid var(--border-soft);
  border-radius: 10px;
  padding: 8px 12px;
  margin: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  flex: 1;
  max-height: 360px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}

section.diagram-bottom > p:last-of-type img {
  max-width: 100%;
  max-height: 342px;
  width: auto;
  height: auto;
  object-fit: contain;
}

/* ==================== SLIDE 5: CODE SPLIT ==================== */
section.code-split {
  display: grid;
  grid-template-columns: 1.12fr 0.88fr;
  grid-template-rows: auto 1fr;
  gap: 12px 20px;
  align-items: stretch;
}

section.code-split > h2 {
  grid-column: 1 / -1;
  grid-row: 1;
  margin-bottom: 0;
}

section.code-split > pre {
  grid-column: 1;
  grid-row: 2;
  font-size: 13.6px;
  line-height: 1.5;
  padding: 16px 18px;
  display: flex;
  align-items: center;
}

section.code-split > ul {
  grid-column: 2;
  grid-row: 2;
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

section.code-split > ul > li {
  flex: 1;
  border-top: none;
  border-left: 4px solid var(--accent-blue);
  padding: 13px 16px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

section.code-split > ul > li:nth-child(2) {
  border-left-color: var(--accent-teal);
}

section.code-split > ul > li:nth-child(3) {
  border-left-color: var(--accent-indigo);
}

section.code-split li > ul > li {
  font-size: 13.8px;
  margin-bottom: 5px;
}

/* ==================== SLIDE 6: PROCESOS Y CONCURRENCIA ==================== */
section.proc-split {
  display: grid;
  grid-template-columns: 0.96fr 1.04fr;
  grid-template-rows: auto auto 1fr;
  gap: 14px 18px;
  align-items: stretch;
}

section.proc-split > h2 {
  grid-column: 1 / -1;
  grid-row: 1;
  margin-bottom: 0;
}

section.proc-split > ul {
  grid-column: 1 / -1;
  grid-row: 2;
  grid-template-columns: 1fr 1fr;
}

section.proc-split > ul > li {
  padding: 14px 16px;
}

section.proc-split li > ul > li {
  font-size: 13.8px;
  margin-bottom: 6px;
}

section.proc-split > pre {
  grid-column: 1;
  grid-row: 3;
  font-size: 15.2px;
  line-height: 1.58;
  padding: 20px 22px;
  display: flex;
  align-items: center;
}

section.proc-split > blockquote {
  grid-column: 2;
  grid-row: 3;
  border-left-color: var(--accent-amber);
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 16px 18px;
  font-size: 14px;
}

section.proc-split > blockquote ul {
  margin: 8px 0 0 0;
  padding-left: 18px;
}

section.proc-split > blockquote li {
  margin-bottom: 6px;
  line-height: 1.42;
}

/* ==================== SLIDE 7: VISTA FISICA ==================== */
section.diagram-top {
  justify-content: space-between;
}

section.diagram-top > p:first-of-type {
  background: #ffffff;
  border: 1px solid var(--border-soft);
  border-radius: 10px;
  padding: 8px 12px;
  margin: 0 0 12px 0;
  display: flex;
  justify-content: center;
  align-items: center;
  max-height: 335px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}

section.diagram-top > p:first-of-type img {
  max-width: 100%;
  max-height: 315px;
  width: auto;
  height: auto;
  object-fit: contain;
}

section.diagram-top > ul {
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  flex: 1;
}

section.diagram-top > ul > li {
  padding: 12px 14px;
  font-size: 14px;
}

section.diagram-top li > ul > li {
  font-size: 13.1px;
  margin-bottom: 5px;
}

/* ==================== SLIDE 8: ESCENARIO A ==================== */
section.steps-flow {
  justify-content: space-between;
}

section.steps-flow > ul {
  grid-template-columns: repeat(4, 1fr);
  gap: 13px;
  flex: 1;
  margin-bottom: 14px;
}

section.steps-flow > ul > li {
  padding: 15px 15px;
  display: flex;
  flex-direction: column;
  font-size: 15px;
}

section.steps-flow li > ul {
  margin-top: 10px;
}

section.steps-flow li > ul > li {
  font-size: 13.9px;
  line-height: 1.44;
  margin-bottom: 9px;
}

section.steps-flow > blockquote {
  border-left-color: var(--accent-teal);
  padding: 13px 18px;
  font-size: 14.2px;
  line-height: 1.5;
}

/* ==================== SLIDE 9: ESCENARIO B + SECUENCIA ==================== */
section.split-seq {
  display: grid;
  grid-template-columns: 0.94fr 1.06fr;
  grid-template-rows: auto 1fr;
  gap: 12px 18px;
  align-items: stretch;
}

section.split-seq > h2 {
  grid-column: 1 / -1;
  grid-row: 1;
  margin-bottom: 0;
}

section.split-seq > ul {
  grid-column: 1;
  grid-row: 2;
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
}

section.split-seq > ul > li {
  flex: 1;
  border-top: none;
  border-left: 4px solid var(--accent-red);
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

section.split-seq > ul > li:nth-child(2) {
  border-left-color: var(--accent-amber);
}

section.split-seq > ul > li:nth-child(3) {
  border-left-color: var(--accent-teal);
}

section.split-seq > ul > li:nth-child(4) {
  border-left-color: var(--accent-blue);
}

section.split-seq li > ul > li {
  font-size: 13.2px;
  margin-bottom: 3px;
}

section.split-seq > p:last-of-type {
  grid-column: 2;
  grid-row: 2;
  background: #ffffff;
  border: 1px solid var(--border-soft);
  border-radius: 10px;
  padding: 5px;
  margin: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  max-height: 575px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}

section.split-seq > p:last-of-type img {
  max-width: 100%;
  max-height: 562px;
  width: auto;
  height: auto;
  object-fit: contain;
}

/* ==================== SLIDE 10: ROADMAP + GANTT ==================== */
section.roadmap {
  justify-content: space-between;
}

section.roadmap table {
  font-size: 11.5px;
  margin-bottom: 8px;
}

section.roadmap th {
  padding: 4.5px 9px;
}

section.roadmap td {
  padding: 3.5px 9px;
}

section.roadmap > p:last-of-type {
  background: #ffffff;
  border: 1px solid var(--border-soft);
  border-radius: 10px;
  padding: 5px 10px;
  margin: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  flex: 1;
  max-height: 340px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}

section.roadmap > p:last-of-type img {
  max-width: 100%;
  max-height: 326px;
  width: auto;
  height: auto;
  object-fit: contain;
}
</style>

<!-- _class: lead -->
<!-- _paginate: false -->

PROGRAMACIÓN DISTRIBUIDA Y COMPONENTES · GRUPO N° 10 · TEMÁTICA #9

# Enviali

### Plataforma Distribuida de Logística y Tracking de Envíos

> **Entrega 1 · Propuesta de Arquitectura 4+1 (`v1-arquitectura`)** — Etapa de diseño sin código de aplicación

- **Integrantes y Rotación de Roles**
  - **Guillermo Gabriel Gimenez** (`179794`) · Lead M1/M3/M5 · QA M2/M4/M6
  - **Mateo Agustin Gomes** (`177320`) · Lead M2/M4/M6 · QA M1/M3/M5
- **Ecosistema Oficial ($0)**
  - **Repositorio:** `github.com/MateoG-2004/enviali`
  - **Portal público:** `https://enviali.vercel.app` (`*.vercel.app`)

---

<!-- _class: grid-2 -->

## Problema a Resolver y Relevancia Laboral

- **Qué hace Enviali y para quién**
  - Centraliza el cálculo tarifario (peso volumétrico y zonas) y la trazabilidad de despachos multi-ecommerce.
  - **Tiendas adheridas:** `tienda-1` (*Indumentaria*) y `tienda-2` (*Alimentos*), extensibles por registro dinámico.
  - **Compradores y Choferes:** seguimiento continuo online, escaneo en depósito y entrega validada con PIN.
- **Eliminación del SPOF y del acoplamiento**
  - Los esquemas centralizados degradan a todas las tiendas ante caída o saturación del servidor único.
  - **Dominios aislados:** cada tienda mantiene su propia BD **SQLite** (`TrackingReplica`) alimentada por **Redis Pub/Sub**.
  - **Failover transparente:** ante caída de Central, el portal consulta directamente la réplica local sin corte.
- **Trazabilidad auditada y validación cruzada**
  - Bitácora cronológica inmutable (`HistorialEstado`) para cada transición registrada en PostgreSQL.
  - **Doble check en depósito:** despacho de tienda (`DESPACHADO_TIENDA`) + escaneo físico de chofer (`EN_TRANSITO`).
  - **Confirmación OTP/PIN 4 dígitos:** hash (`otp_hash`) en BD; entrega (`ENTREGADO`) solo con PIN del comprador.
- **Temática #9 y correlato laboral real**
  - Alinea con **Temática #9 (*Logística y tracking de envíos*)**: heterogeneidad, eventos, concurrencia y tolerancia a fallas.
  - Refleja la arquitectura demandada por **Mercado Envíos, Andreani y última milla** (gateways multi-tenant, picos tipo *Hot Sale* y antifraude en destino).

---

<!-- _class: stack-3 -->

## Stack 100% Gratuito ($0) · Arquitectura Python-First

- **Capa Pública ($0 · HTTPS)**
  - **Portal Web:** `FastAPI + Jinja2 + CSS CDN + HTMX/JS mínimo` en **Vercel Hobby** (`https://enviali.vercel.app`).
  - **Exposición para demos:** **Cloudflare Tunnel (`cloudflared`)** conecta los contenedores locales por HTTPS sin VPS ni dominio pago.
- **Núcleo Docker (`enviali-net`)**
  - **Nginx:** API Gateway unificado, TLS autofirmado (M5) y balanceo (M6).
  - **Central (`FastAPI` + `PostgreSQL`):** tarifas, envíos, JWT, OTP/PIN y control optimista.
  - **Redis:** Pub/Sub de eventos (M3), Service Registry con TTL (M4) y caché (M6).
- **Nodos E-Commerce Aislados**
  - **Tienda 1 (`Indumentaria`)** y **Tienda 2 (`Alimentos`)**: contenedores `FastAPI` independientes con **SQLite** propia.
  - Worker suscriptor Pub/Sub en segundo plano + endpoint `/replica/tracking` + Circuit Breaker (M6).

| Capa / Función | Tecnologías ($0 / Open Source) | Rol en la Arquitectura |
|---|---|---|
| **Lenguaje, API y Contratos** | `Python 3.12+` · `FastAPI` · `Uvicorn` · `Pydantic v2` | Asincronía nativa, tipado estricto y generación automática **OpenAPI / Swagger** |
| **Persistencia y ORM** | `SQLAlchemy 2.x` · `PostgreSQL` · `SQLite` | Integridad ACID en Central (`PostgreSQL`) y aislamiento autónomo en tiendas (`SQLite`) |
| **Seguridad, HTTP y Carga** | `PyJWT` · `Passlib/bcrypt` · `HTTPX` · `Tenacity` · `Locust` | Roles RBAC, hash de PIN 4 dígitos, reintentos/Circuit Breaker y tests de estrés |

---

<!-- _class: diagram-bottom -->

## Vista Lógica: Persistencia Desacoplada (PostgreSQL vs. SQLite)

- **Nodo Central — PostgreSQL (Fuente Maestra ACID)**
  - `TiendaRegistrada` (multi-tenant, `api_key_hash`) y `Usuario` (`ADMIN | TIENDA | CHOFER | COMPRADOR`).
  - `TarifaZona` (Zonas 1, 2 y 3) y `Dimensiones` (`calcular_peso_volumetrico()`, `peso_facturable()`).
  - `Envio` (agregado raíz con `tracking_code`, `otp_hash` y **`version`**) + `HistorialEstado` (bitácora inmutable).
- **Tiendas E-Commerce — SQLite Aislado (Cero SPOF)**
  - `Producto` (catálogo local con SKU, stock y dimensiones físicas para cotizar en checkout).
  - `OrdenLocal` (compra y costo de envío) y `TrackingReplica` (`version_central`, `pendiente_reconciliacion`).
  - Cada tienda opera su archivo SQLite independiente sin compartir tablas con Central ni entre tiendas.

![Diagrama de Clases — Modelo Lógico de Enviali](diagramas/modelo-logico.png)

---

<!-- _class: code-split -->

## Vista de Desarrollo: Modularidad Python y GitHub Flow

```text
enviali/
├── portal_web/           # Vercel Hobby (*.vercel.app)
│   ├── app.py            # FastAPI SSR + failover
│   ├── templates/        # Jinja2 + CSS CDN + HTMX/JS
│   └── clients/          # HTTPX -> cloudflared / GW
├── services/
│   ├── central/          # Nodo Central (PostgreSQL)
│   │   ├── routers/      # REST: tarifas, envios, auth
│   │   ├── domain/       # Tarifario, version, OTP/PIN
│   │   ├── models/       # ORM SQLAlchemy + Pydantic v2
│   │   └── events/       # Redis Pub/Sub + Registry TTL
│   └── ecommerce/        # Base tienda-1 y tienda-2
│       ├── routers/      # Catálogo, checkout, /replica
│       ├── models/       # SQLite (Producto, Orden, Rep.)
│       ├── clients/      # Retry + Circuit Breaker (M6)
│       └── worker/       # Suscriptor Redis Pub/Sub
├── infra/                # Compose, Nginx, Locust
└── docs/                 # entrega-0..6 (v0..v6)
```

- **Contratos OpenAPI / Swagger y Validación**
  - Esquemas **Pydantic v2** y **SQLAlchemy 2.x** tipan cada payload entre `portal_web`, `central` y tiendas.
  - Documentación interactiva `/docs` generada automáticamente y expuesta vía Gateway en M4.
- **Código Único Parametrizable Multi-Tienda**
  - `services/ecommerce/` instancia `tienda-1` (*Indumentaria*) y `tienda-2` (*Alimentos*) mediante variables de entorno y SQLite propio.
- **Gobernanza GitHub Flow (`main` protegida)**
  - Prohibido pushear directo a `main`; ramas efímeras `feature/m<modulo>-<descripcion>` ligadas a Issues.
  - Todo cambio exige **Pull Request con ≥1 aprobación cruzada** y tags ASCII oficiales (`v0-plan-proyecto`..`v6-final`).

---

<!-- _class: proc-split -->

## Vista de Procesos: Flujos Híbridos y Control Optimista

- **Canal Síncrono (REST HTTP / HTTPS)**
  - `POST /api/v1/cotizar`: Gateway Nginx → Central calcula tarifa volumétrica y zonal inmediata en checkout.
  - `POST /api/v1/envios`: emite `tracking_code` y PIN OTP de 4 dígitos (`otp_hash` en PostgreSQL).
  - `PATCH .../estado` y `POST .../entregar`: mutaciones validadas de depósito y entrega.
- **Canal Asíncrono (Redis Pub/Sub)**
  - Tras confirmar en PostgreSQL, Central ejecuta `PUBLISH` en `enviali.envios.eventos` con `{tracking_code, tienda_id, estado, version}`.
  - Workers en `tienda-1` y `tienda-2` filtran por `tienda_id` y actualizan `TrackingReplica` idempotentemente (`evento.version > version_central`).

```sql
-- Control optimista sin bloqueos distribuidos
UPDATE envios
SET estado = :nuevo,
    version = version + 1,
    updated_at = NOW()
WHERE id = :id
  AND version = :v_esperada;
```

> **Concurrencia Resuelta — Doble Escritura Simultánea**
> *Caso:* doble escaneo rápido en depósito o chofer entregando mientras un admin corrige en Central.
> - **Si `rowcount == 1`:** transición válida; asienta `HistorialEstado` y publica `version + 1` en Redis.
> - **Si `rowcount == 0`:** otra transacción ya incrementó `version`. Central aborta sin *lost update* y devuelve **`HTTP 409 Conflict`**, obligando a re-leer antes de reintentar.

---

<!-- _class: diagram-top -->

## Vista Física: Topología Distribuida $0 y Evolución M2 → M6

![Topología Física de Despliegue $0 — Enviali](diagramas/topologia-fisica.png)

- **M2–M3 · Contenedores y Eventos**
  - `enviali-net` con `central` + `postgres`, `tienda-1/2` + `SQLite` y `redis` Pub/Sub.
  - Control optimista `version` en PostgreSQL y portal en Vercel Hobby.
- **M4 · Middleware y Contratos**
  - **Nginx** como API Gateway unificado.
  - **Service Registry** en Redis mediante heartbeats con **TTL** y OpenAPI/Swagger.
- **M5 · Seguridad y Failover**
  - **JWT** por roles (`TIENDA`, `CHOFER`, `ADMIN`) y verificación **OTP/PIN** 4 dígitos.
  - **HTTPS/TLS** (Vercel/`cloudflared` + Nginx autofirmado) y failover directo a SQLite.
- **M6 · Escalabilidad y Resiliencia**
  - **Circuit Breaker** + **Retry con backoff y Caché Redis** de cotizaciones.
  - Balanceo Nginx con `--scale central=3` validado con **Locust**.

---

<!-- _class: steps-flow -->

## Escenario A (+1): Compra, Cotización, Doble Check y OTP/PIN

- **1 · Cotización Volumétrica**
  - Comprador elige producto en `tienda-1` y zona (**1:** Cba Capital, **2:** Interior / Gran Cba, **3:** Nacional).
  - `POST /api/v1/cotizar` en `central` calcula `(L × A × H) / 5000`, compara contra `peso_real_kg` y aplica multiplicador zonal.
  - Devuelve costo de envío inmediato al checkout sin persistir aún el despacho.
- **2 · Alta y PIN OTP 4 Dígitos**
  - Confirmada `OrdenLocal` en SQLite, `POST /api/v1/envios` crea `Envio` (`CREADO`, `version = 1`).
  - Genera PIN aleatorio de 4 dígitos (`otp_hash` en PostgreSQL) y retorna `tracking_code` + PIN al comprador.
  - Publica evento en Redis Pub/Sub para inicializar `TrackingReplica` en `tienda-1`.
- **3 · Doble Check en Depósito**
  - `tienda-1` marca despacho saliente (`DESPACHADO_TIENDA`, `v1 → v2`).
  - Operador escanea ingreso físico en depósito (`EN_TRANSITO`, `v_esp = 2`) mediante `PATCH .../estado`.
  - Si otro operador escanea en simultáneo (`rowcount == 0`), Central devuelve **`HTTP 409 Conflict`**.
- **4 · Entrega Validada con PIN**
  - En domicilio, el comprador dicta su PIN de 4 dígitos al chofer.
  - `POST /api/v1/envios/{id}/entregar` valida contra `otp_hash` con `version = 3`.
  - Transiciona a `ENTREGADO` (`v4`), audita en `HistorialEstado` y replica por Pub/Sub.

> **Máquina de Estados:** `CREADO (v1)` → `DESPACHADO_TIENDA (v2)` → `EN_TRANSITO (v3)` → `ENTREGADO (v4)`
> **Regla Tarifaria y Antifraude:** `peso_facturable = max(peso_real_kg, (L × A × H) / 5000)` · Doble barrera física (depósito) + presencial (OTP/PIN 4 dígitos).

---

<!-- _class: split-seq -->

## Escenario B (+1): Resiliencia sin SPOF y Secuencia E2E

- **1 · Caída Abrupta del Nodo Central**
  - El contenedor `central` (o `postgres`) se detiene por falla de proceso o partición de red.
  - Las tiendas en `enviali-net` conservan autonomía operativa total en sus SQLite locales.
- **2 · Detección y Failover Inmediato**
  - El comprador consulta `GET /tracking/{code}` en `https://enviali.vercel.app`.
  - Ante `502`/`503` o timeout (y Circuit Breaker abierto en M6), el portal enruta a `/replica/tracking/{code}` en `tienda-1`.
- **3 · Lectura Local SQLite (Cero SPOF)**
  - `tienda-1` lee `TrackingReplica` en SQLite y responde `HTTP 200 OK` con estado, marca temporal y `modo_contingencia: true`.
  - El seguimiento permanece disponible para el comprador sin degradación ni interrupción.
- **4 · Recuperación y Reconciliación**
  - Al restaurarse `central`, se reconcilian eventos (`pendiente_reconciliacion`) vía Redis Pub/Sub.
  - Se restablece la consistencia eventual entre PostgreSQL y `tienda-1` / `tienda-2`.

![Diagrama de Secuencia — Escenarios A y B de Enviali](diagramas/secuencia-escenarios.png)

---

<!-- _class: roadmap -->

## Roadmap de Sprints (0..6), Tags Oficiales y Roles

| Entrega | Sprint / Semanas | Módulo | Alcance Principal del Hito | Tag Oficial | Lead / Reviewer |
|---|---|---|---|---|---|
| **Entrega 0** | Sprint 1 (Sem 1) | M1: Arquitectura | Plan de proyecto, GitHub Flow, WBS, Gantt e Issues | `v0-plan-proyecto` | Lead: G. Gimenez · QA: M. Gomes |
| **Entrega 1** | Sprint 1 (Sem 2) | M1: Arquitectura | Propuesta 4+1, diagramas y presentación (sin código) | `v1-arquitectura` | Lead: G. Gimenez · QA: M. Gomes |
| **Entrega 2** | Sprint 2 (Sem 3–4) | M2: Infraestructura | Docker Compose (`enviali-net`), PostgreSQL/SQLite y Vercel | `v2-infraestructura` | Lead: M. Gomes · QA: G. Gimenez |
| **Entrega 3** | Sprint 3 (Sem 5–7) | M3: Comunicación | REST síncrono, Redis Pub/Sub y control optimista (`409`) | `v3-comunicacion` | Lead: G. Gimenez · QA: M. Gomes |
| **Entrega 4** | Sprint 4 (Sem 8–10) | M4: Middleware | Contratos OpenAPI/Swagger, Nginx Gateway y Registry TTL | `v4-middleware` | Lead: M. Gomes · QA: G. Gimenez |
| **Entrega 5** | Sprint 5 (Sem 11–13) | M5: Seguridad | JWT por roles, OTP/PIN, HTTPS/TLS, failover y amenazas | `v5-seguridad` | Lead: G. Gimenez · QA: M. Gomes |
| **Entrega 6** | Sprint 6 (Sem 14–15) | M6: Escalabilidad | Circuit Breaker, Retry/Caché, `--scale central=3`, Locust | `v6-final` | Lead: M. Gomes · QA: G. Gimenez |

![Cronograma de 15 Semanas — Enviali](../entrega-0/diagramas/cronograma-gantt.png)

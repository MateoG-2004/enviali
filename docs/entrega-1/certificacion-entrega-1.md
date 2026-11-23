# Certificación de Entrega — Entrega 1: Propuesta de Arquitectura

**Módulo 1 — Introducción a la programación distribuida**  
*Etapa sin código de aplicación: base conceptual, justificación de temática y mapeo completo al modelo 4+1 de Kruchten.*

---

## Datos generales

| Campo | Valor |
|---|---|
| **Grupo N°** | 10 |
| **Integrantes** | Guillermo Gabriel Gimenez (Leg. `179794`) · Mateo Agustin Gomes (Leg. `177320`) |
| **Temática** | Logística y tracking de envíos (Temática #9) — *Enviali S.R.L.* |
| **Dominio / Repositorio** | https://github.com/MateoG-2004/enviali (Portal público gratuito: https://enviali.vercel.app) |
| **Área / Sector empresarial** | Movilidad y logística · E-commerce y última milla |
| **Tag / Release de esta entrega** | `v1-arquitectura` |
| **Fecha de entrega** | 23/11/2026 |

---

## Checklist de la entrega (Auditoría QA — Mateo Gomes)

| Requisito de la entrega | Cumple | Justificación breve / evidencia |
|---|---|---|
| El problema a resolver está descripto con claridad (qué hace el sistema y para quién). | [x] Sí | Descripto en [`informe-arquitectura-4+1.md` (Sección 1)](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/informe-arquitectura-4%2B1.md#1-problema-a-resolver): eliminación de SPOF en logística multi-ecommerce, cotización volumétrica/zonas y trazabilidad con doble check + OTP/PIN para tiendas, compradores y choferes. |
| La temática elegida está justificada, incluyendo su correlato real en el mercado de trabajo. | [x] Sí | Justificada en [`informe-arquitectura-4+1.md` (Sección 2)](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/informe-arquitectura-4%2B1.md#2-justificaci%C3%B3n-y-correlato-laboral): alineación con Temática #9 y demanda regional (Mercado Envíos, Andreani, última milla y picos de e-commerce). |
| **Vista Lógica:** están identificadas las clases/entidades principales del dominio elegido. | [x] Sí | Entidades de Nodo Central en PostgreSQL (`Envio`, `Dimensiones`, `TarifaZona`, `HistorialEstado`, `Usuario`, `TiendaRegistrada`) y de Tiendas en SQLite (`Producto`, `OrdenLocal`, `TrackingReplica`), con diagrama en [`modelo-logico.png`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/diagramas/modelo-logico.png). |
| **Vista de Desarrollo:** hay una primera idea de cómo se organizará el código (módulos/servicios). | [x] Sí | Organización 100% Python modular (`portal_web/` FastAPI+Jinja2 en Vercel Hobby, `services/central/`, `services/ecommerce/`, `infra/`) detallada en [`informe-arquitectura-4+1.md`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/informe-arquitectura-4%2B1.md). |
| **Vista de Procesos:** se identificó al menos un punto de concurrencia o sincronización esperado. | [x] Sí | Comunicación híbrida (REST síncrono + Redis Pub/Sub asíncrono) y resolución formal de doble actualización simultánea de estado mediante control optimista por columna `version` (`HTTP 409 Conflict`). |
| **Vista Física:** se planteó cuántos nodos/máquinas tendrá el sistema y cómo se relacionan. | [x] Sí | Topología 100% gratuita (\$0): Portal en Vercel Hobby (`*.vercel.app`) + Cloudflare Tunnel HTTPS + contenedores Docker Compose en `enviali-net` (`gateway/nginx`, `central`, `postgres-central`, `redis`, `tienda-1`, `tienda-2`). Ver [`topologia-fisica.png`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/diagramas/topologia-fisica.png). |
| **Escenarios (+1):** hay al menos un caso de uso concreto descripto atravesando las cuatro vistas. | [x] Sí | Dos escenarios completos atravesando las 4 vistas (Escenario A: compra + cotización volumétrica + doble check + PIN; Escenario B: failover local ante caída del Nodo Central) con diagrama en [`secuencia-escenarios.png`](https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/diagramas/secuencia-escenarios.png). |

---

## Verificaciones adicionales de QA (Sprint 1)

- [x] **Cero código de aplicación** en el repositorio durante Sprint 1.
- [x] **Costo \$0 verificado:** cero menciones residuales a `enviali.com.ar`, dominios pagos o servicios pagos.
- [x] **Coherencia Git y Scrum:** estrategia unificada a GitHub Flow (`main` protegida + PRs cruzados `#9`–`#14`), 7 tags oficiales (`v0-plan-proyecto`..`v6-final`), tablero activo en GitHub Projects.
- [x] **Release previo publicado:** [`v0-plan-proyecto`](https://github.com/MateoG-2004/enviali/releases/tag/v0-plan-proyecto).

---

## Evidencia adicional (Links en GitHub)

- **Carpeta de Entrega 1:** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-1
- **Carpeta de Entrega 0 (Plan del proyecto corregido):** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-0
- **Informe de Propuesta de Arquitectura 4+1:** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/informe-arquitectura-4%2B1.md
- **Diagramas de la propuesta (Mermaid + PNG):** https://github.com/MateoG-2004/enviali/tree/main/docs/entrega-1/diagramas
- **Infografía descriptiva y técnica:** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/infografia-enviali.png
- **Presentación (PDF + fuente Marp):** https://github.com/MateoG-2004/enviali/blob/main/docs/entrega-1/presentacion-entrega-1.pdf
- **Tablero Scrum (GitHub Projects):** https://github.com/users/MateoG-2004/projects/1

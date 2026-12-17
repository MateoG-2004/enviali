"""Portal Web Público de Enviali (Módulos 2–6 — FastAPI + Jinja2 + HTMX)."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import time

from fastapi import FastAPI, Form, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import httpx

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

JWT_COOKIE_NAME = "enviali_token"
SERVICE_VERSION = "0.6.0"

STATE_LABELS: dict[str, str] = {
    "CREADO": "Creado",
    "DESPACHADO_TIENDA": "Despachado",
    "EN_TRANSITO": "En tránsito",
    "ENTREGADO": "Entregado",
}
STATE_PROGRESS: dict[str, int] = {
    "CREADO": 18,
    "DESPACHADO_TIENDA": 45,
    "EN_TRANSITO": 72,
    "ENTREGADO": 100,
}
STEP_ORDER: tuple[str, ...] = ("CREADO", "DESPACHADO_TIENDA", "EN_TRANSITO", "ENTREGADO")

STORE_COORDS: dict[str, dict[str, object]] = {
    "tienda-1": {"lat": -34.5885, "lng": -58.4304, "label": "Tienda 1 · Palermo, CABA"},
    "tienda-2": {"lat": -34.5614, "lng": -58.4565, "label": "Tienda 2 · Belgrano, CABA"},
}
DEPOT_COORDS: dict[str, object] = {
    "lat": -34.6352,
    "lng": -58.3958,
    "label": "Depósito Central Enviali · Parque Patricios",
}
ZONE_DESTINATIONS: dict[int, tuple[dict[str, object], ...]] = {
    1: (
        {"lat": -34.6037, "lng": -58.3816, "label": "Microcentro, CABA"},
        {"lat": -34.6158, "lng": -58.4333, "label": "Caballito, CABA"},
        {"lat": -34.5446, "lng": -58.4894, "label": "Vicente López, GBA"},
    ),
    2: (
        {"lat": -34.9205, "lng": -57.9536, "label": "La Plata, Buenos Aires"},
        {"lat": -34.4587, "lng": -58.9142, "label": "Pilar, Buenos Aires"},
        {"lat": -32.9442, "lng": -60.6505, "label": "Rosario, Santa Fe"},
    ),
    3: (
        {"lat": -31.4201, "lng": -64.1888, "label": "Córdoba Capital"},
        {"lat": -31.6107, "lng": -60.6973, "label": "Santa Fe Capital"},
        {"lat": -32.8895, "lng": -68.8458, "label": "Mendoza Capital"},
    ),
}


@dataclass(frozen=True)
class NodeSpec:
    """Configuración declarativa de un nodo consultado por el portal."""

    node_id: str
    label: str
    role: str
    env_var: str
    default_url: str
    count_field: str
    count_unit: str


NODE_SPECS: tuple[NodeSpec, ...] = (
    NodeSpec("central", "Nodo Central", "Tarifas, Envíos, JWT y OTP", "CENTRAL_API_URL", "http://central:8000", "tarifas_count", "tarifas"),
    NodeSpec("tienda-1", "Tienda 1", "E-commerce Indumentaria", "TIENDA1_API_URL", "http://tienda-1:8000", "productos_count", "productos"),
    NodeSpec("tienda-2", "Tienda 2", "E-commerce Alimentos", "TIENDA2_API_URL", "http://tienda-2:8000", "productos_count", "productos"),
)
NODE_MAP: dict[str, NodeSpec] = {spec.node_id: spec for spec in NODE_SPECS}
STORE_SPECS: tuple[NodeSpec, ...] = (NODE_MAP["tienda-1"], NODE_MAP["tienda-2"])

CATALOG_BY_STORE: dict[str, list[dict[str, object]]] = {
    "tienda-1": [
        {"sku": "IND-REM-001", "nombre": "Remera Algodón Enviali", "precio": 18500.0, "largo_cm": 30.0, "ancho_cm": 25.0, "alto_cm": 4.0, "peso_kg": 0.35},
        {"sku": "IND-CAM-002", "nombre": "Campera Urbana Impermeable", "precio": 64000.0, "largo_cm": 45.0, "ancho_cm": 35.0, "alto_cm": 12.0, "peso_kg": 0.95},
    ],
    "tienda-2": [
        {"sku": "ALI-YER-001", "nombre": "Yerba Mate Orgánica 1kg", "precio": 6200.0, "largo_cm": 22.0, "ancho_cm": 14.0, "alto_cm": 9.0, "peso_kg": 1.05},
        {"sku": "ALI-CAF-002", "nombre": "Café Molido Especialidad 500g", "precio": 14900.0, "largo_cm": 18.0, "ancho_cm": 11.0, "alto_cm": 8.0, "peso_kg": 0.55},
    ],
}

SEED_DIRECTORY: tuple[dict[str, str], ...] = (
    {"email": "admin@enviali.local", "nombre": "Administrador Enviali", "rol": "ADMIN", "tienda_id": "-"},
    {"email": "tienda1@enviali.local", "nombre": "Tienda 1 Indumentaria", "rol": "TIENDA", "tienda_id": "tienda-1"},
    {"email": "tienda2@enviali.local", "nombre": "Tienda 2 Alimentos", "rol": "TIENDA", "tienda_id": "tienda-2"},
    {"email": "chofer@enviali.local", "nombre": "Chofer Depósito y Ruta", "rol": "CHOFER", "tienda_id": "-"},
)


def _demo_accounts() -> list[dict[str, str]]:
    return [
        {
            "label": "Tienda 1 — Indumentaria",
            "scope": "Mis envíos · Nuevo · Réplica",
            "email": os.getenv("TIENDA1_EMAIL", "tienda1@enviali.local").strip(),
            "password": os.getenv("TIENDA1_PASSWORD", "tienda123"),
        },
        {
            "label": "Tienda 2 — Alimentos",
            "scope": "Mis envíos · Nuevo · Réplica",
            "email": os.getenv("TIENDA2_EMAIL", "tienda2@enviali.local").strip(),
            "password": os.getenv("TIENDA2_PASSWORD", "tienda234"),
        },
        {
            "label": "Chofer",
            "scope": "Doble check · Entrega OTP",
            "email": "chofer@enviali.local",
            "password": os.getenv("CHOFER_PASSWORD", "chofer123"),
        },
        {
            "label": "Administrador",
            "scope": "Envíos · Infraestructura · Usuarios",
            "email": "admin@enviali.local",
            "password": os.getenv("ADMIN_PASSWORD", "admin123"),
        },
    ]


def _build_tls_verify() -> ssl.SSLContext | bool:
    """Construye verificación TLS explícita contra la CA interna si existe el certificado."""
    ca_path = (os.getenv("TLS_CA_CERT", "") or os.getenv("SSL_CERT_FILE", "")).strip()
    if ca_path and Path(ca_path).is_file():
        return ssl.create_default_context(cafile=ca_path)
    return True


def _node_url(spec: NodeSpec) -> str:
    raw = os.getenv(spec.env_var, "").strip()
    return (raw or spec.default_url).rstrip("/")


def _gateway_base_url() -> str:
    return os.getenv("GATEWAY_URL", "").strip().rstrip("/")


def _gateway_public_url() -> str:
    raw = os.getenv("GATEWAY_PUBLIC_URL", "").strip().rstrip("/")
    return raw or "https://localhost:8443"


def _auth_headers(request: Request) -> dict[str, str]:
    token = request.cookies.get(JWT_COOKIE_NAME, "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def _is_https_request(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").strip().lower()
    return request.url.scheme == "https" or forwarded == "https"


def _extract_error_detail(resp: httpx.Response) -> object:
    try:
        payload = resp.json()
        if isinstance(payload, dict) and "detail" in payload:
            return payload["detail"]
        return payload
    except ValueError:
        return resp.text or f"HTTP {resp.status_code}"


def _format_error_message(detail: object) -> str:
    if isinstance(detail, dict):
        msg = detail.get("message") or detail.get("error")
        err = detail.get("error")
        if msg and err and err not in str(msg):
            return f"{err}: {msg}"
        return str(msg or detail)
    return str(detail)


def _enrich_envio(item: dict[str, object]) -> dict[str, object]:
    estado = str(item.get("estado", "CREADO"))
    enriched = dict(item)
    enriched["estado_label"] = STATE_LABELS.get(estado, estado)
    enriched["progress"] = STATE_PROGRESS.get(estado, 18)
    tienda_id = str(item.get("tienda_id", ""))
    enriched["store_label"] = NODE_MAP[tienda_id].label if tienda_id in NODE_MAP else tienda_id
    return enriched


def _plural_es(count: object, singular: str, plural: str) -> str:
    n = _safe_int(count, 0)
    return singular if n == 1 else plural


def _pick_destination(tracking_code: str, zona_codigo: int, ultima_ubicacion: str) -> dict[str, object]:
    zona = zona_codigo if zona_codigo in ZONE_DESTINATIONS else 2
    anchors = ZONE_DESTINATIONS[zona]
    digest = hashlib.sha256(tracking_code.encode("utf-8")).digest()
    base = anchors[digest[0] % len(anchors)]
    lat_jitter = ((digest[1] / 255.0) - 0.5) * 0.014
    lng_jitter = ((digest[2] / 255.0) - 0.5) * 0.014
    label = ultima_ubicacion.strip() if ultima_ubicacion.strip() else str(base["label"])
    return {
        "lat": round(float(base["lat"]) + lat_jitter, 5),
        "lng": round(float(base["lng"]) + lng_jitter, 5),
        "label": label,
    }


def _build_map_context(
    tracking_code: str,
    store_id: str,
    estado: str,
    zona_codigo: int,
    ultima_ubicacion: str,
    role: str,
) -> dict[str, object]:
    origin = dict(STORE_COORDS.get(store_id, STORE_COORDS["tienda-1"]))
    depot = dict(DEPOT_COORDS)
    dest = _pick_destination(tracking_code, zona_codigo, ultima_ubicacion)
    estado_norm = estado if estado in STATE_PROGRESS else "CREADO"
    progress = STATE_PROGRESS.get(estado_norm, 18)

    if role == "PUBLIC":
        digest = hashlib.sha256(f"pub:{tracking_code}".encode("utf-8")).digest()

        def _jitter(idx: int, scale: float) -> tuple[float, float]:
            b1 = digest[(idx * 2) % len(digest)]
            b2 = digest[(idx * 2 + 1) % len(digest)]
            return (((b1 / 255.0) - 0.5) * scale, ((b2 / 255.0) - 0.5) * scale)

        o_dlat, o_dlng = _jitter(1, 0.011)
        d_dlat, d_dlng = _jitter(2, 0.015)
        origin_approx = {
            "lat": round(float(origin["lat"]) + o_dlat, 4),
            "lng": round(float(origin["lng"]) + o_dlng, 4),
            "label": "Zona de origen aproximada",
        }
        destination_approx = {
            "lat": round(float(dest["lat"]) + d_dlat, 4),
            "lng": round(float(dest["lng"]) + d_dlng, 4),
            "label": "Zona de destino aproximada",
        }

        raw_anchors = [
            (origin_approx["lat"], origin_approx["lng"]),
            (
                float(origin["lat"]) * 0.5 + float(depot["lat"]) * 0.5,
                float(origin["lng"]) * 0.5 + float(depot["lng"]) * 0.5,
            ),
            (float(depot["lat"]), float(depot["lng"])),
            (
                float(depot["lat"]) * 0.45 + float(dest["lat"]) * 0.55,
                float(depot["lng"]) * 0.45 + float(dest["lng"]) * 0.55,
            ),
            (destination_approx["lat"], destination_approx["lng"]),
        ]
        checkpoints: list[list[float]] = []
        for idx, (alat, alng) in enumerate(raw_anchors):
            if idx in (0, 4):
                checkpoints.append([round(alat, 4), round(alng, 4)])
            else:
                jlat, jlng = _jitter(idx + 3, 0.012)
                checkpoints.append([round(alat + jlat, 4), round(alng + jlng, 4)])

        cp_by_estado = {
            "CREADO": 0,
            "DESPACHADO_TIENDA": 1,
            "EN_TRANSITO": 3,
            "ENTREGADO": 4,
        }
        return {
            "mode": "approx",
            "tracking_code": tracking_code,
            "estado": estado_norm,
            "estado_label": STATE_LABELS.get(estado_norm, estado_norm),
            "progress": progress,
            "origin_approx": origin_approx,
            "destination_approx": destination_approx,
            "checkpoints": checkpoints,
            "current_checkpoint": cp_by_estado.get(estado_norm, 0),
            "radius_m": 1800,
            "privacy_note": "Ubicación aproximada por checkpoints · Privacidad activa",
        }

    return {
        "mode": "exact",
        "tracking_code": tracking_code,
        "estado": estado_norm,
        "estado_label": STATE_LABELS.get(estado_norm, estado_norm),
        "progress": progress,
        "origin": origin,
        "depot": depot,
        "destination": dest,
        "ultima_ubicacion": ultima_ubicacion or str(dest["label"]),
    }


def _build_driver_map_context(envios: list[dict[str, object]], estado: str) -> dict[str, object]:
    stops: list[dict[str, object]] = []
    for item in envios:
        code = str(item.get("tracking_code", ""))
        store_id = str(item.get("tienda_id", "tienda-1"))
        zona = _safe_int(item.get("zona_codigo"), 2)
        ubic = str(item.get("ultima_ubicacion", ""))
        origin = dict(STORE_COORDS.get(store_id, STORE_COORDS["tienda-1"]))
        dest = _pick_destination(code, zona, ubic)
        stops.append({
            "tracking_code": code,
            "store_label": str(item.get("store_label", store_id)),
            "ultima_ubicacion": ubic,
            "zona_codigo": zona,
            "origin": origin,
            "destination": dest,
            "progress": _safe_int(item.get("progress"), 45),
        })
    return {
        "mode": "driver",
        "stage": estado,
        "depot": dict(DEPOT_COORDS),
        "stops": stops,
    }


def _role_context(user: dict[str, object] | None) -> dict[str, object]:
    if not user:
        return {
            "role": "PUBLIC",
            "tienda_id": None,
            "store_label": None,
            "trigger_label": "Iniciar sesión",
            "default_tab": "track",
            "tabs": [
                {"id": "track", "label": "Rastrear", "icon": "search"},
                {"id": "status", "label": "Estado", "icon": "nodes"},
            ],
        }

    rol = str(user.get("rol", "PUBLIC")).upper()
    if rol == "TIENDA":
        tienda_id = str(user.get("tienda_id") or "tienda-1")
        store_label = NODE_MAP[tienda_id].label if tienda_id in NODE_MAP else tienda_id
        return {
            "role": "TIENDA",
            "tienda_id": tienda_id,
            "store_label": store_label,
            "trigger_label": store_label,
            "default_tab": "store-shipments",
            "tabs": [
                {"id": "store-shipments", "label": "Mis envíos", "icon": "list"},
                {"id": "store-new", "label": "Nuevo envío", "icon": "box"},
                {"id": "store-replica", "label": "Mi réplica", "icon": "nodes"},
            ],
        }

    if rol == "CHOFER":
        return {
            "role": "CHOFER",
            "tienda_id": None,
            "store_label": None,
            "trigger_label": "Chofer",
            "default_tab": "driver-deliveries",
            "tabs": [
                {"id": "driver-deliveries", "label": "Entregas", "icon": "truck"},
                {"id": "driver-search", "label": "Buscar", "icon": "search"},
            ],
        }

    return {
        "role": "ADMIN",
        "tienda_id": None,
        "store_label": None,
        "trigger_label": "Admin",
        "default_tab": "admin-shipments",
        "tabs": [
            {"id": "admin-shipments", "label": "Envíos", "icon": "list"},
            {"id": "admin-infra", "label": "Infraestructura", "icon": "nodes"},
            {"id": "admin-users", "label": "Usuarios", "icon": "users"},
        ],
    }


def _down_result(spec: NodeSpec, url: str, latency_ms: float, detail: str) -> dict[str, object]:
    return {
        "node_id": spec.node_id,
        "label": spec.label,
        "role": spec.role,
        "url": url,
        "status": "DOWN",
        "probe_status": "not ready",
        "hostname": "-",
        "db_engine": "-",
        "records": "-",
        "latency_ms": latency_ms,
        "detail": detail,
    }


async def check_node(client: httpx.AsyncClient, spec: NodeSpec) -> dict[str, object]:
    """Consulta `/health` de un nodo y degrada a DOWN sin propagar excepciones."""
    url = _node_url(spec)
    started = time.perf_counter()
    try:
        response = await client.get(f"{url}/health")
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        if response.status_code != 200:
            return _down_result(spec, url, latency_ms, f"HTTP {response.status_code}")

        payload = response.json()
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            return _down_result(spec, url, latency_ms, "Respuesta no saludable")

        count = payload.get(spec.count_field)
        unit = _plural_es(count, spec.count_unit.rstrip("s"), spec.count_unit)
        records = f"{count} {unit}" if count is not None else "-"
        return {
            "node_id": spec.node_id,
            "label": spec.label,
            "role": spec.role,
            "url": url,
            "status": "UP",
            "probe_status": "live + ready",
            "hostname": payload.get("hostname", "-"),
            "db_engine": payload.get("db_engine", "-"),
            "records": records,
            "latency_ms": latency_ms,
            "detail": "OK",
        }
    except (httpx.HTTPError, ValueError) as exc:
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return _down_result(spec, url, latency_ms, type(exc).__name__)


async def collect_nodes_status(client: httpx.AsyncClient) -> dict[str, object]:
    """Consulta en paralelo el estado de los nodos configurados."""
    nodos = list(await asyncio.gather(*(check_node(client, spec) for spec in NODE_SPECS)))
    up_count = sum(1 for nodo in nodos if nodo["status"] == "UP")
    gateway_url = _gateway_base_url()
    central_up = any(n["node_id"] == "central" and n["status"] == "UP" for n in nodos)
    return {
        "nodos": nodos,
        "up_count": up_count,
        "total_count": len(nodos),
        "central_up": central_up,
        "checked_at": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
        "portal_hostname": socket.gethostname(),
        "gateway_url": gateway_url or "http://localhost:8090",
        "gateway_public_url": _gateway_public_url(),
        "gateway_configured": bool(gateway_url),
    }


async def _fetch_json(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str] | None = None,
) -> dict[str, object]:
    try:
        resp = await client.get(url, headers=headers or None)
        if resp.status_code == 200:
            return {"ok": True, "status_code": 200, "data": resp.json()}
        detail = _extract_error_detail(resp)
        return {"ok": False, "status_code": resp.status_code, "detail": _format_error_message(detail)}
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "status_code": 503, "detail": type(exc).__name__}


async def _fetch_current_user(client: httpx.AsyncClient, request: Request) -> dict[str, object] | None:
    headers = _auth_headers(request)
    if not headers:
        return None
    central_url = _node_url(NODE_MAP["central"])
    res = await _fetch_json(client, f"{central_url}/api/v1/auth/me", headers=headers)
    if res["ok"] and isinstance(res.get("data"), dict):
        return res["data"]
    return None


async def _patch_estado(
    client: httpx.AsyncClient,
    central_url: str,
    tracking_code: str,
    nuevo_estado: str,
    version_esperada: int,
    actor_rol: str,
    ultima_ubicacion: str | None = None,
    headers: dict[str, str] | None = None,
    otp_pin: str | None = None,
    observacion: str | None = None,
) -> dict[str, object]:
    body: dict[str, object] = {
        "nuevo_estado": nuevo_estado,
        "version_esperada": version_esperada,
        "actor_rol": actor_rol,
    }
    if ultima_ubicacion:
        body["ultima_ubicacion"] = ultima_ubicacion
    if observacion:
        body["observacion"] = observacion
    if otp_pin:
        body["otp_pin"] = otp_pin
    try:
        resp = await client.patch(
            f"{central_url}/api/v1/envios/{tracking_code}/estado",
            json=body,
            headers=headers or None,
        )
        try:
            payload = resp.json()
        except ValueError:
            payload = {"detail": resp.text}
        return {"actor": actor_rol, "status_code": resp.status_code, "payload": payload}
    except httpx.HTTPError as exc:
        return {"actor": actor_rol, "status_code": 503, "payload": {"detail": type(exc).__name__}}


async def _resolve_product_spec(client: httpx.AsyncClient, store_id: str, sku: str) -> dict[str, object] | None:
    spec = NODE_MAP.get(store_id, NODE_MAP["tienda-1"])
    store_url = _node_url(spec)
    res = await _fetch_json(client, f"{store_url}/productos")
    if res["ok"] and isinstance(res.get("data"), list):
        for prod in res["data"]:
            if isinstance(prod, dict) and prod.get("sku") == sku:
                return prod
    for prod in CATALOG_BY_STORE.get(store_id, []):
        if prod["sku"] == sku:
            return prod
    return None


def _normalize_cb_state(raw: object) -> str:
    val = str(raw or "").strip().lower().replace("_", "-")
    if val in {"closed", "open", "half-open"}:
        return val
    if val == "halfopen":
        return "half-open"
    return "unavailable"


def _safe_int(raw: object, default: int = 0) -> int:
    try:
        return int(raw) if raw is not None else default
    except (TypeError, ValueError):
        return default


async def _collect_failover_items(client: httpx.AsyncClient, store_id: str) -> list[dict[str, object]]:
    specs = [NODE_MAP[store_id]] if store_id in {"tienda-1", "tienda-2"} else list(STORE_SPECS)

    async def _one(spec: NodeSpec) -> dict[str, object]:
        url = _node_url(spec)
        res = await _fetch_json(client, f"{url}/failover/status")
        if res["ok"] and isinstance(res.get("data"), dict):
            data = dict(res["data"])
            data["store_label"] = spec.label
            data["ok"] = True
            raw_cb = data.get("circuit_breaker")
            if isinstance(raw_cb, dict):
                cb_norm = dict(raw_cb)
                cb_norm["state"] = _normalize_cb_state(raw_cb.get("state"))
                data["circuit_breaker"] = cb_norm
            elif isinstance(raw_cb, str) and raw_cb.strip():
                data["circuit_breaker"] = {"state": _normalize_cb_state(raw_cb)}
            return data
        return {
            "ok": False,
            "store_id": spec.node_id,
            "store_label": spec.label,
            "mode": "unavailable",
            "failover_active": True,
            "central_available": False,
            "discovery_source": "-",
            "replicas_disponibles": "-",
            "last_sync_at": None,
            "detail": f"Nodo inaccesible ({res['detail']})",
        }

    return list(await asyncio.gather(*(_one(s) for s in specs)))


async def _collect_circuit_breakers(client: httpx.AsyncClient, store_id: str) -> list[dict[str, object]]:
    specs = [NODE_MAP[store_id]] if store_id in {"tienda-1", "tienda-2"} else list(STORE_SPECS)
    gw = _gateway_base_url()

    async def _one(spec: NodeSpec) -> dict[str, object]:
        target_url = (
            f"{gw}/{spec.node_id}/resiliencia/circuit-breaker"
            if gw
            else f"{_node_url(spec)}/resiliencia/circuit-breaker"
        )
        res = await _fetch_json(client, target_url)
        if res["ok"] and isinstance(res.get("data"), dict):
            data = res["data"]
            return {
                "ok": True,
                "status_code": 200,
                "store_id": str(data.get("store_id") or spec.node_id),
                "store_label": spec.label,
                "state": _normalize_cb_state(data.get("state")),
                "fail_counter": _safe_int(data.get("fail_counter"), 0),
                "fail_max": _safe_int(data.get("fail_max"), 3),
                "reset_timeout_seconds": _safe_int(data.get("reset_timeout_seconds"), 15),
                "retry_max_attempts": _safe_int(data.get("retry_max_attempts"), 2),
                "opened_count": _safe_int(data.get("opened_count"), 0),
                "target_url": target_url,
                "detail": None,
            }
        status_code = _safe_int(res.get("status_code"), 503)
        detail = (
            "Endpoint M6 pendiente en backend (HTTP 404)"
            if status_code == 404
            else f"No disponible ({res.get('detail', 'error')})"
        )
        return {
            "ok": False,
            "status_code": status_code,
            "store_id": spec.node_id,
            "store_label": spec.label,
            "state": "unavailable",
            "fail_counter": 0,
            "fail_max": 3,
            "reset_timeout_seconds": 15,
            "retry_max_attempts": 2,
            "opened_count": 0,
            "target_url": target_url,
            "detail": detail,
        }

    return list(await asyncio.gather(*(_one(s) for s in specs)))


async def _fetch_cache_metrics(client: httpx.AsyncClient) -> dict[str, object]:
    base_url = _gateway_base_url() or _node_url(NODE_MAP["central"])
    target_url = f"{base_url}/api/v1/resiliencia/cache"
    res = await _fetch_json(client, target_url)
    if res["ok"] and isinstance(res.get("data"), dict):
        data = res["data"]
        try:
            raw_ratio = float(data.get("hit_ratio", 0.0) or 0.0)
        except (TypeError, ValueError):
            raw_ratio = 0.0
        hit_ratio_pct = round(raw_ratio * 100.0, 1) if raw_ratio <= 1.0 else round(raw_ratio, 1)
        hit_ratio_pct = max(0.0, min(100.0, hit_ratio_pct))
        return {
            "ok": True,
            "status_code": 200,
            "target_url": target_url,
            "enabled": bool(data.get("enabled", False)),
            "ttl_seconds": _safe_int(data.get("ttl_seconds"), 60),
            "hits": _safe_int(data.get("hits"), 0),
            "misses": _safe_int(data.get("misses"), 0),
            "invalidations": _safe_int(data.get("invalidations"), 0),
            "hit_ratio_pct": hit_ratio_pct,
            "instance_id": str(data.get("instance_id") or "-"),
            "detail": None,
        }
    status_code = _safe_int(res.get("status_code"), 503)
    detail = (
        "Endpoint M6 pendiente en Central (HTTP 404)"
        if status_code == 404
        else str(res.get("detail", "No disponible"))
    )
    return {
        "ok": False,
        "status_code": status_code,
        "target_url": target_url,
        "detail": detail,
    }


def _build_timeline(central_res: dict[str, object], replica_res: dict[str, object]) -> list[dict[str, object]]:
    estado_actual = ""
    historial_map: dict[str, dict[str, object]] = {}

    if central_res["ok"] and isinstance(central_res.get("data"), dict):
        cdata = central_res["data"]
        estado_actual = str(cdata.get("estado", ""))
        for h in cdata.get("historial", []) or []:
            if isinstance(h, dict):
                st = str(h.get("estado_nuevo", ""))
                if st:
                    historial_map[st] = h
    elif replica_res["ok"] and isinstance(replica_res.get("data"), dict):
        estado_actual = str(replica_res["data"].get("estado_actual", ""))

    current_idx = STEP_ORDER.index(estado_actual) if estado_actual in STEP_ORDER else -1
    steps: list[dict[str, object]] = []
    for idx, step_key in enumerate(STEP_ORDER):
        hist = historial_map.get(step_key)
        is_done = current_idx >= 0 and (idx < current_idx or (estado_actual == "ENTREGADO" and idx == 3))
        is_current = current_idx >= 0 and idx == current_idx and estado_actual != "ENTREGADO"
        ts_raw = str(hist.get("timestamp", "")) if hist else ""
        ts_short = ts_raw[11:19] + " UTC" if len(ts_raw) >= 19 else ts_raw
        actor = str(hist.get("actor_rol", "")) if hist else ""
        meta = f"{actor} · {ts_short}".strip(" ·") if (actor or ts_short) else ("Completado" if is_done else "Pendiente")
        steps.append({
            "key": step_key,
            "label": STATE_LABELS.get(step_key, step_key),
            "is_done": is_done,
            "is_current": is_current,
            "meta": meta,
        })
    return steps


def create_app(http_client: httpx.AsyncClient | None = None) -> FastAPI:
    """Construye la aplicación FastAPI SSR del Portal Web Público."""
    timeout_s = float(os.getenv("HEALTH_TIMEOUT_SECONDS", "2.0"))
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.filters["plural_es"] = _plural_es

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        if http_client is not None:
            app_instance.state.http_client = http_client
            yield
            return

        async with httpx.AsyncClient(timeout=timeout_s, verify=_build_tls_verify()) as managed_client:
            app_instance.state.http_client = managed_client
            yield

    application = FastAPI(title="Enviali - Portal Web Público", version=SERVICE_VERSION, lifespan=lifespan)
    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    async def _run_with_client(request: Request, fn):
        client: httpx.AsyncClient | None = getattr(request.app.state, "http_client", None)
        if client is not None:
            return await fn(client)
        async with httpx.AsyncClient(timeout=timeout_s, verify=_build_tls_verify()) as ephemeral_client:
            return await fn(ephemeral_client)

    @application.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        async def _load(client: httpx.AsyncClient) -> dict[str, object]:
            nodes_ctx, current_user = await asyncio.gather(
                collect_nodes_status(client),
                _fetch_current_user(client, request),
            )
            role_ctx = _role_context(current_user)
            role = str(role_ctx["role"])
            envios_ctx: dict[str, object] = {"ok": False, "envios": [], "detail": None}
            failover_items: list[dict[str, object]] = []

            if role in {"TIENDA", "ADMIN"}:
                central_url = _node_url(NODE_MAP["central"])
                list_res = await _fetch_json(client, f"{central_url}/api/v1/envios", headers=_auth_headers(request))
                if list_res["ok"] and isinstance(list_res.get("data"), list):
                    envios = [_enrich_envio(e) for e in list_res["data"] if isinstance(e, dict)]
                    envios_ctx = {"ok": True, "envios": envios, "detail": None}
                else:
                    envios_ctx = {"ok": False, "envios": [], "detail": list_res.get("detail")}

            if role == "TIENDA" and role_ctx["tienda_id"]:
                failover_items = await _collect_failover_items(client, str(role_ctx["tienda_id"]))

            store_id = str(role_ctx["tienda_id"] or "tienda-1")
            return {
                **nodes_ctx,
                "current_user": current_user,
                **role_ctx,
                "demo_accounts": _demo_accounts(),
                "store_catalog": CATALOG_BY_STORE.get(store_id, []),
                "envios_ctx": envios_ctx,
                "failover_items": failover_items,
                "seed_users": SEED_DIRECTORY,
            }

        context = await _run_with_client(request, _load)
        return templates.TemplateResponse(request, "index.html", context)

    @application.post("/acciones/login", response_class=HTMLResponse)
    async def accion_login(
        request: Request,
        email: str = Form(...),
        password: str = Form(...),
    ) -> HTMLResponse:
        central_url = _node_url(NODE_MAP["central"])

        async def _call(client: httpx.AsyncClient) -> dict[str, object]:
            try:
                resp = await client.post(
                    f"{central_url}/api/v1/auth/login",
                    json={"email": email.strip(), "password": password},
                )
                if resp.status_code == 200:
                    return {"ok": True, "status_code": 200, "data": resp.json()}
                return {
                    "ok": False,
                    "status_code": resp.status_code,
                    "detail": _format_error_message(_extract_error_detail(resp)),
                }
            except (httpx.HTTPError, ValueError) as exc:
                return {"ok": False, "status_code": 503, "detail": f"Central no disponible ({type(exc).__name__})"}

        res = await _run_with_client(request, _call)
        if not res["ok"]:
            return templates.TemplateResponse(request, "_login_feedback.html", res)

        data = res["data"]
        user = data.get("user", {}) if isinstance(data, dict) else {}
        token = str(data.get("access_token", "")) if isinstance(data, dict) else ""
        max_age = int(data.get("expires_in", 3600)) if isinstance(data, dict) else 3600

        html_resp = templates.TemplateResponse(
            request,
            "_login_feedback.html",
            {"ok": True, "user": user},
            headers={"HX-Redirect": "/"},
        )
        html_resp.set_cookie(
            key=JWT_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            max_age=max_age,
            path="/",
        )
        return html_resp

    @application.post("/acciones/logout", response_class=HTMLResponse)
    async def accion_logout(request: Request) -> HTMLResponse:
        resp = templates.TemplateResponse(
            request,
            "_login_feedback.html",
            {"ok": True, "logged_out": True},
            headers={"HX-Redirect": "/"},
        )
        resp.delete_cookie(key=JWT_COOKIE_NAME, path="/")
        return resp

    @application.get("/partials/nodos", response_class=HTMLResponse)
    async def partials_nodos(request: Request) -> HTMLResponse:
        context = await _run_with_client(request, collect_nodes_status)
        return templates.TemplateResponse(request, "_nodos.html", context)

    @application.get("/partials/registry", response_class=HTMLResponse)
    async def partials_registry(request: Request) -> HTMLResponse:
        base_url = _gateway_base_url() or _node_url(NODE_MAP["central"])
        target_url = f"{base_url}/api/v1/registry"
        registry_res = await _run_with_client(request, lambda client: _fetch_json(client, target_url))
        raw_data = registry_res.get("data", {})
        services = raw_data.get("services", []) if isinstance(raw_data, dict) else []
        central_instances = [s for s in services if isinstance(s, dict) and s.get("service") == "central"]
        central_count = len(central_instances)
        context = {
            "ok": registry_res["ok"],
            "target_url": target_url,
            "status_code": registry_res["status_code"],
            "detail": registry_res.get("detail"),
            "data": raw_data,
            "central_count": central_count,
            "scaled_central": central_count > 1,
        }
        return templates.TemplateResponse(request, "_registry.html", context)

    @application.post("/acciones/cotizar", response_class=HTMLResponse)
    async def accion_cotizar(
        request: Request,
        store_id: str = Form("tienda-1"),
        producto_sku: str = Form(...),
        cantidad: int = Form(1),
        zona_codigo: int = Form(2),
    ) -> HTMLResponse:
        central_url = _node_url(NODE_MAP["central"])

        async def _call(client: httpx.AsyncClient) -> dict[str, object]:
            prod = await _resolve_product_spec(client, store_id, producto_sku.strip())
            if prod is None:
                return {"ok": False, "status_code": 404, "detail": f"SKU no encontrado: {producto_sku}"}
            try:
                qty = max(1, cantidad)
                resp = await client.post(
                    f"{central_url}/api/v1/cotizar",
                    json={
                        "largo_cm": float(prod["largo_cm"]),
                        "ancho_cm": float(prod["ancho_cm"]),
                        "alto_cm": float(prod["alto_cm"]) * qty,
                        "peso_real_kg": float(prod["peso_kg"]) * qty,
                        "zona_codigo": zona_codigo,
                    },
                )
                if resp.status_code == 200:
                    return {"ok": True, "data": resp.json(), "producto": prod, "cantidad": qty}
                return {
                    "ok": False,
                    "status_code": resp.status_code,
                    "detail": _format_error_message(_extract_error_detail(resp)),
                }
            except (httpx.HTTPError, ValueError) as exc:
                return {"ok": False, "status_code": 503, "detail": type(exc).__name__}

        result = await _run_with_client(request, _call)
        return templates.TemplateResponse(request, "_cotizacion.html", result)

    @application.post("/acciones/checkout", response_class=HTMLResponse)
    async def accion_checkout(
        request: Request,
        store_id: str = Form("tienda-1"),
        producto_sku: str = Form(...),
        cantidad: int = Form(1),
        zona_codigo: int = Form(2),
        comprador_email: str = Form(...),
        direccion_destino: str = Form(...),
    ) -> HTMLResponse:
        spec = NODE_MAP.get(store_id, NODE_MAP["tienda-1"])
        store_url = _node_url(spec)

        async def _call(client: httpx.AsyncClient) -> dict[str, object]:
            try:
                resp = await client.post(
                    f"{store_url}/checkout",
                    json={
                        "producto_sku": producto_sku.strip(),
                        "cantidad": cantidad,
                        "zona_codigo": zona_codigo,
                        "comprador_email": comprador_email.strip(),
                        "direccion_destino": direccion_destino.strip(),
                    },
                )
                try:
                    data = resp.json()
                except ValueError:
                    data = {"detail": resp.text}
                if resp.status_code == 201:
                    return {"ok": True, "kind": "checkout", "data": data}
                return {"ok": False, "kind": "checkout", "status_code": resp.status_code, "detail": data.get("detail", data)}
            except httpx.HTTPError as exc:
                return {"ok": False, "kind": "checkout", "status_code": 503, "detail": type(exc).__name__}

        result = await _run_with_client(request, _call)
        headers = {"HX-Trigger": "enviali:envios-changed"} if result.get("ok") else None
        return templates.TemplateResponse(request, "_resultado_m3.html", result, headers=headers)

    @application.post("/acciones/avanzar-estado", response_class=HTMLResponse)
    async def accion_avanzar_estado(
        request: Request,
        tracking_code: str = Form(...),
        nuevo_estado: str = Form(...),
        version_esperada: int = Form(...),
        actor_rol: str = Form("OPERADOR"),
        ultima_ubicacion: str = Form(""),
        otp_pin: str = Form(""),
        observacion: str = Form(""),
    ) -> HTMLResponse:
        central_url = _node_url(NODE_MAP["central"])
        headers = _auth_headers(request)
        res = await _run_with_client(
            request,
            lambda client: _patch_estado(
                client,
                central_url,
                tracking_code.strip(),
                nuevo_estado.strip(),
                version_esperada,
                actor_rol.strip(),
                ultima_ubicacion.strip() or None,
                headers=headers,
                otp_pin=otp_pin.strip() or None,
                observacion=observacion.strip() or None,
            ),
        )
        ok = res["status_code"] == 200
        context = {
            "ok": ok,
            "kind": "estado",
            "status_code": res["status_code"],
            "data": res["payload"] if ok else None,
            "detail": None if ok else res["payload"].get("detail", res["payload"]),
        }
        resp_headers = {"HX-Trigger": "enviali:envios-changed"} if ok else None
        return templates.TemplateResponse(request, "_resultado_m3.html", context, headers=resp_headers)

    @application.post("/acciones/entregar", response_class=HTMLResponse)
    async def accion_entregar(
        request: Request,
        tracking_code: str = Form(...),
        version_esperada: int = Form(...),
        otp_pin: str = Form(""),
        ultima_ubicacion: str = Form("Entregado en destino"),
        observacion: str = Form(""),
    ) -> HTMLResponse:
        pin = otp_pin.strip()
        if len(pin) != 4 or not pin.isdigit():
            return templates.TemplateResponse(
                request,
                "_resultado_m3.html",
                {
                    "ok": False,
                    "kind": "estado",
                    "status_code": 400,
                    "detail": "Ingresá los 4 dígitos numéricos del OTP/PIN.",
                },
            )

        central_url = _node_url(NODE_MAP["central"])
        headers = _auth_headers(request)
        body: dict[str, object] = {
            "version_esperada": version_esperada,
            "otp_pin": pin,
            "ultima_ubicacion": ultima_ubicacion.strip() or "Entregado en destino",
        }
        if observacion.strip():
            body["observacion"] = observacion.strip()

        async def _call(client: httpx.AsyncClient) -> dict[str, object]:
            try:
                resp = await client.post(
                    f"{central_url}/api/v1/envios/{tracking_code.strip()}/entregar",
                    json=body,
                    headers=headers or None,
                )
                try:
                    payload = resp.json()
                except ValueError:
                    payload = {"detail": resp.text}
                ok = resp.status_code == 200
                return {
                    "ok": ok,
                    "kind": "estado",
                    "status_code": resp.status_code,
                    "data": payload if ok else None,
                    "detail": None if ok else payload.get("detail", payload),
                }
            except httpx.HTTPError as exc:
                return {"ok": False, "kind": "estado", "status_code": 503, "detail": type(exc).__name__}

        context = await _run_with_client(request, _call)
        resp_headers = {"HX-Trigger": "enviali:envios-changed"} if context.get("ok") else None
        return templates.TemplateResponse(request, "_resultado_m3.html", context, headers=resp_headers)

    @application.post("/acciones/probar-concurrencia", response_class=HTMLResponse)
    async def accion_probar_concurrencia(
        request: Request,
        tracking_code: str = Form(...),
        nuevo_estado: str = Form("DESPACHADO_TIENDA"),
        version_esperada: int = Form(1),
    ) -> HTMLResponse:
        central_url = _node_url(NODE_MAP["central"])
        code = tracking_code.strip()
        headers = _auth_headers(request)

        async def _call(client: httpx.AsyncClient) -> list[dict[str, object]]:
            return list(
                await asyncio.gather(
                    _patch_estado(
                        client,
                        central_url,
                        code,
                        nuevo_estado.strip(),
                        version_esperada,
                        "TIENDA",
                        "Depósito Origen",
                        headers=headers,
                    ),
                    _patch_estado(
                        client,
                        central_url,
                        code,
                        nuevo_estado.strip(),
                        version_esperada,
                        "CHOFER",
                        "Plataforma Carga",
                        headers=headers,
                    ),
                )
            )

        resultados = await _run_with_client(request, _call)
        return templates.TemplateResponse(
            request,
            "_concurrencia.html",
            {"tracking_code": code, "version_esperada": version_esperada, "resultados": resultados},
        )

    @application.get("/partials/envios", response_class=HTMLResponse)
    async def partials_envios(
        request: Request,
        q: str = Query(""),
        store_filter: str = Query("ALL"),
        selected: str = Query(""),
    ) -> HTMLResponse:
        headers = _auth_headers(request)
        if not headers:
            return templates.TemplateResponse(
                request,
                "_envios_lista.html",
                {"ok": False, "envios": [], "detail": "Iniciá sesión para consultar tus envíos.", "selected": ""},
            )

        central_url = _node_url(NODE_MAP["central"])
        res = await _run_with_client(request, lambda client: _fetch_json(client, f"{central_url}/api/v1/envios", headers=headers))
        if not res["ok"] or not isinstance(res.get("data"), list):
            return templates.TemplateResponse(
                request,
                "_envios_lista.html",
                {"ok": False, "envios": [], "detail": res.get("detail", "No disponible"), "selected": ""},
            )

        query_norm = q.strip().lower()
        store_norm = store_filter.strip()
        envios: list[dict[str, object]] = []
        for raw in res["data"]:
            if not isinstance(raw, dict):
                continue
            item = _enrich_envio(raw)
            if store_norm not in {"", "ALL"} and item.get("tienda_id") != store_norm:
                continue
            if query_norm:
                haystack = f"{item.get('tracking_code', '')} {item.get('tienda_id', '')} {item.get('ultima_ubicacion', '')} {item.get('orden_externa_id', '')}".lower()
                if query_norm not in haystack:
                    continue
            envios.append(item)

        selected_code = selected.strip() or (str(envios[0]["tracking_code"]) if envios else "")
        return templates.TemplateResponse(
            request,
            "_envios_lista.html",
            {"ok": True, "envios": envios, "detail": None, "selected": selected_code},
        )

    @application.get("/partials/envio-detalle", response_class=HTMLResponse)
    async def partials_envio_detalle(
        request: Request,
        tracking_code: str = Query(...),
        store_id: str = Query("tienda-1"),
    ) -> HTMLResponse:
        code = tracking_code.strip()
        central_url = _node_url(NODE_MAP["central"])
        spec = NODE_MAP.get(store_id, NODE_MAP["tienda-1"])
        store_url = _node_url(spec)

        async def _load(client: httpx.AsyncClient) -> dict[str, object]:
            central_res, replica_res, current_user = await asyncio.gather(
                _fetch_json(client, f"{central_url}/api/v1/envios/{code}"),
                _fetch_json(client, f"{store_url}/replica/tracking/{code}"),
                _fetch_current_user(client, request),
            )
            envio_data = central_res.get("data") if central_res["ok"] and isinstance(central_res.get("data"), dict) else None
            resolved_store = str(envio_data.get("tienda_id", store_id)) if envio_data else store_id
            resolved_spec = NODE_MAP.get(resolved_store, spec)
            if resolved_store != spec.node_id:
                replica_res = await _fetch_json(client, f"{_node_url(resolved_spec)}/replica/tracking/{code}")

            timeline = _build_timeline(central_res, replica_res)
            role_ctx = _role_context(current_user)
            enriched = _enrich_envio(envio_data) if envio_data else None
            map_config_json: str | None = None
            if enriched:
                map_ctx = _build_map_context(
                    tracking_code=code,
                    store_id=resolved_spec.node_id,
                    estado=str(enriched.get("estado", "CREADO")),
                    zona_codigo=_safe_int(enriched.get("zona_codigo"), 2),
                    ultima_ubicacion=str(enriched.get("ultima_ubicacion", "")),
                    role=str(role_ctx["role"]),
                )
                map_config_json = json.dumps(map_ctx, ensure_ascii=False)
            elif replica_res["ok"] and isinstance(replica_res.get("data"), dict):
                rdata = replica_res["data"]
                map_ctx = _build_map_context(
                    tracking_code=code,
                    store_id=resolved_spec.node_id,
                    estado=str(rdata.get("estado_actual", "CREADO")),
                    zona_codigo=2,
                    ultima_ubicacion=str(rdata.get("ultima_ubicacion", "")),
                    role=str(role_ctx["role"]),
                )
                map_config_json = json.dumps(map_ctx, ensure_ascii=False)
            return {
                "tracking_code": code,
                "store_id": resolved_spec.node_id,
                "store_label": resolved_spec.label,
                "central_res": central_res,
                "replica_res": replica_res,
                "envio": enriched,
                "timeline": timeline,
                "role": role_ctx["role"],
                "current_user": current_user,
                "map_config_json": map_config_json,
            }

        context = await _run_with_client(request, _load)
        return templates.TemplateResponse(request, "_envio_detalle.html", context)

    @application.get("/partials/chofer-entregas", response_class=HTMLResponse)
    async def partials_chofer_entregas(
        request: Request,
        estado: str = Query("DESPACHADO_TIENDA"),
    ) -> HTMLResponse:
        headers = _auth_headers(request)
        if not headers:
            return templates.TemplateResponse(
                request,
                "_chofer_entregas.html",
                {"ok": False, "envios": [], "estado": estado, "detail": "Iniciá sesión como Chofer para operar entregas."},
            )

        central_url = _node_url(NODE_MAP["central"])
        res = await _run_with_client(request, lambda client: _fetch_json(client, f"{central_url}/api/v1/envios", headers=headers))
        if not res["ok"] or not isinstance(res.get("data"), list):
            return templates.TemplateResponse(
                request,
                "_chofer_entregas.html",
                {"ok": False, "envios": [], "estado": estado, "detail": res.get("detail", "No disponible")},
            )

        target_estado = estado.strip() or "DESPACHADO_TIENDA"
        envios = [
            _enrich_envio(e)
            for e in res["data"]
            if isinstance(e, dict) and str(e.get("estado", "")) == target_estado
        ]
        driver_map_json = json.dumps(_build_driver_map_context(envios, target_estado), ensure_ascii=False) if envios else None
        return templates.TemplateResponse(
            request,
            "_chofer_entregas.html",
            {
                "ok": True,
                "envios": envios,
                "estado": target_estado,
                "detail": None,
                "driver_map_json": driver_map_json,
            },
        )

    @application.get("/partials/tracking", response_class=HTMLResponse)
    async def partials_tracking(
        request: Request,
        tracking_code: str = Query(...),
        store_id: str = Query("tienda-1"),
    ) -> HTMLResponse:
        code = tracking_code.strip()
        central_url = _node_url(NODE_MAP["central"])
        spec = NODE_MAP.get(store_id, NODE_MAP["tienda-1"])
        store_url = _node_url(spec)

        async def _call(client: httpx.AsyncClient) -> dict[str, object]:
            has_cookie = bool(_auth_headers(request))
            if has_cookie:
                central_res, replica_res, current_user = await asyncio.gather(
                    _fetch_json(client, f"{central_url}/api/v1/envios/{code}"),
                    _fetch_json(client, f"{store_url}/replica/tracking/{code}"),
                    _fetch_current_user(client, request),
                )
            else:
                central_res, replica_res = await asyncio.gather(
                    _fetch_json(client, f"{central_url}/api/v1/envios/{code}"),
                    _fetch_json(client, f"{store_url}/replica/tracking/{code}"),
                )
                current_user = None

            map_role = str(_role_context(current_user)["role"])
            map_config_json: str | None = None
            if central_res["ok"] and isinstance(central_res.get("data"), dict):
                cdata = central_res["data"]
                map_config_json = json.dumps(
                    _build_map_context(
                        tracking_code=code,
                        store_id=str(cdata.get("tienda_id") or spec.node_id),
                        estado=str(cdata.get("estado", "CREADO")),
                        zona_codigo=_safe_int(cdata.get("zona_codigo"), 2),
                        ultima_ubicacion=str(cdata.get("ultima_ubicacion", "")),
                        role=map_role,
                    ),
                    ensure_ascii=False,
                )
            elif replica_res["ok"] and isinstance(replica_res.get("data"), dict):
                rdata = replica_res["data"]
                map_config_json = json.dumps(
                    _build_map_context(
                        tracking_code=code,
                        store_id=str(rdata.get("store_id") or spec.node_id),
                        estado=str(rdata.get("estado_actual", "CREADO")),
                        zona_codigo=2,
                        ultima_ubicacion=str(rdata.get("ultima_ubicacion", "")),
                        role=map_role,
                    ),
                    ensure_ascii=False,
                )

            return {
                "tracking_code": code,
                "store_label": spec.label,
                "central_res": central_res,
                "replica_res": replica_res,
                "timeline": _build_timeline(central_res, replica_res),
                "map_config_json": map_config_json,
                "map_role": map_role,
            }

        context = await _run_with_client(request, _call)
        return templates.TemplateResponse(request, "_tracking.html", context)

    @application.get("/partials/failover", response_class=HTMLResponse)
    async def partials_failover(
        request: Request,
        store_id: str = Query("all"),
    ) -> HTMLResponse:
        items = await _run_with_client(request, lambda client: _collect_failover_items(client, store_id.strip()))
        return templates.TemplateResponse(request, "_failover.html", {"items": items, "store_id": store_id})

    @application.get("/partials/circuit-breaker", response_class=HTMLResponse)
    async def partials_circuit_breaker(
        request: Request,
        store_id: str = Query("all"),
    ) -> HTMLResponse:
        clean_store = store_id.strip()
        items = await _run_with_client(request, lambda client: _collect_circuit_breakers(client, clean_store))
        return templates.TemplateResponse(
            request,
            "_circuit_breaker.html",
            {
                "items": items,
                "store_id": clean_store,
                "single_store": clean_store in {"tienda-1", "tienda-2"},
            },
        )

    @application.get("/partials/cache", response_class=HTMLResponse)
    async def partials_cache(request: Request) -> HTMLResponse:
        context = await _run_with_client(request, _fetch_cache_metrics)
        return templates.TemplateResponse(request, "_cache.html", context)

    @application.post("/acciones/reconciliar", response_class=HTMLResponse)
    async def accion_reconciliar(
        request: Request,
        store_id: str = Form("all"),
    ) -> HTMLResponse:
        specs = [NODE_MAP[store_id]] if store_id in {"tienda-1", "tienda-2"} else list(STORE_SPECS)

        async def _one(client: httpx.AsyncClient, spec: NodeSpec) -> dict[str, object]:
            url = _node_url(spec)
            try:
                resp = await client.post(f"{url}/replica/reconciliar")
                if resp.status_code == 200:
                    data = resp.json()
                    return {"ok": True, "store_label": spec.label, "data": data}
                return {
                    "ok": False,
                    "store_label": spec.label,
                    "status_code": resp.status_code,
                    "detail": _format_error_message(_extract_error_detail(resp)),
                }
            except (httpx.HTTPError, ValueError) as exc:
                return {"ok": False, "store_label": spec.label, "status_code": 503, "detail": type(exc).__name__}

        async def _call(client: httpx.AsyncClient) -> list[dict[str, object]]:
            return list(await asyncio.gather(*(_one(client, s) for s in specs)))

        resultados = await _run_with_client(request, _call)
        any_ok = any(r["ok"] for r in resultados)
        resp_headers = {"HX-Trigger": "enviali:failover-changed"} if any_ok else None
        return templates.TemplateResponse(request, "_reconciliacion.html", {"resultados": resultados}, headers=resp_headers)

    @application.post("/acciones/crear-usuario", response_class=HTMLResponse)
    async def accion_crear_usuario(
        request: Request,
        email: str = Form(...),
        nombre: str = Form(...),
        password: str = Form(...),
        rol: str = Form(...),
        tienda_id: str = Form(""),
    ) -> HTMLResponse:
        central_url = _node_url(NODE_MAP["central"])
        headers = _auth_headers(request)
        body: dict[str, object] = {
            "email": email.strip(),
            "nombre": nombre.strip(),
            "password": password,
            "rol": rol.strip().upper(),
        }
        if body["rol"] == "TIENDA" and tienda_id.strip():
            body["tienda_id"] = tienda_id.strip()

        async def _call(client: httpx.AsyncClient) -> dict[str, object]:
            try:
                resp = await client.post(
                    f"{central_url}/api/v1/auth/usuarios",
                    json=body,
                    headers=headers or None,
                )
                if resp.status_code == 201:
                    return {"ok": True, "status_code": 201, "data": resp.json()}
                return {
                    "ok": False,
                    "status_code": resp.status_code,
                    "detail": _format_error_message(_extract_error_detail(resp)),
                }
            except (httpx.HTTPError, ValueError) as exc:
                return {"ok": False, "status_code": 503, "detail": type(exc).__name__}

        result = await _run_with_client(request, _call)
        return templates.TemplateResponse(request, "_usuario_resultado.html", result)

    @application.get("/health")
    def health() -> dict[str, str]:
        """Healthcheck propio del portal para verificación local y en nube."""
        return {
            "status": "ok",
            "service": "portal-web",
            "hostname": socket.gethostname(),
        }

    return application


app = create_app()

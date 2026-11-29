"""Portal Web Público de Enviali (Módulos 2, 3 y 4 — FastAPI + Jinja2 + HTMX)."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import socket
import time

from fastapi import FastAPI, Form, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
import httpx

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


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
    NodeSpec("central", "Nodo Central", "Tarifas, Envíos, Pub/Sub y Registry", "CENTRAL_API_URL", "http://central:8000", "tarifas_count", "tarifas"),
    NodeSpec("tienda-1", "Tienda 1", "E-commerce Indumentaria", "TIENDA1_API_URL", "http://tienda-1:8000", "productos_count", "productos"),
    NodeSpec("tienda-2", "Tienda 2", "E-commerce Alimentos", "TIENDA2_API_URL", "http://tienda-2:8000", "productos_count", "productos"),
)
NODE_MAP: dict[str, NodeSpec] = {spec.node_id: spec for spec in NODE_SPECS}


def _node_url(spec: NodeSpec) -> str:
    raw = os.getenv(spec.env_var, "").strip()
    return (raw or spec.default_url).rstrip("/")


def _gateway_base_url() -> str:
    return os.getenv("GATEWAY_URL", "").strip().rstrip("/")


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
        records = f"{count} {spec.count_unit}" if count is not None else "-"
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
    return {
        "nodos": nodos,
        "up_count": up_count,
        "total_count": len(nodos),
        "checked_at": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
        "portal_hostname": socket.gethostname(),
        "gateway_url": gateway_url or "http://localhost:8090",
        "gateway_configured": bool(gateway_url),
    }


async def _patch_estado(
    client: httpx.AsyncClient,
    central_url: str,
    tracking_code: str,
    nuevo_estado: str,
    version_esperada: int,
    actor_rol: str,
    ultima_ubicacion: str | None = None,
) -> dict[str, object]:
    body: dict[str, object] = {
        "nuevo_estado": nuevo_estado,
        "version_esperada": version_esperada,
        "actor_rol": actor_rol,
    }
    if ultima_ubicacion:
        body["ultima_ubicacion"] = ultima_ubicacion
    try:
        resp = await client.patch(f"{central_url}/api/v1/envios/{tracking_code}/estado", json=body)
        try:
            payload = resp.json()
        except ValueError:
            payload = {"detail": resp.text}
        return {"actor": actor_rol, "status_code": resp.status_code, "payload": payload}
    except httpx.HTTPError as exc:
        return {"actor": actor_rol, "status_code": 503, "payload": {"detail": type(exc).__name__}}


async def _fetch_json(client: httpx.AsyncClient, url: str) -> dict[str, object]:
    try:
        resp = await client.get(url)
        if resp.status_code == 200:
            return {"ok": True, "status_code": 200, "data": resp.json()}
        try:
            detail = resp.json().get("detail", f"HTTP {resp.status_code}")
        except ValueError:
            detail = f"HTTP {resp.status_code}"
        return {"ok": False, "status_code": resp.status_code, "detail": detail}
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "status_code": 503, "detail": type(exc).__name__}


def create_app(http_client: httpx.AsyncClient | None = None) -> FastAPI:
    """Construye la aplicación FastAPI SSR del Portal Web Público."""
    timeout_s = float(os.getenv("HEALTH_TIMEOUT_SECONDS", "2.0"))
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        if http_client is not None:
            app_instance.state.http_client = http_client
            yield
            return

        async with httpx.AsyncClient(timeout=timeout_s) as managed_client:
            app_instance.state.http_client = managed_client
            yield

    application = FastAPI(title="Enviali - Portal Web Público", version="0.4.0", lifespan=lifespan)

    async def _run_with_client(request: Request, fn):
        client: httpx.AsyncClient | None = getattr(request.app.state, "http_client", None)
        if client is not None:
            return await fn(client)
        async with httpx.AsyncClient(timeout=timeout_s) as ephemeral_client:
            return await fn(ephemeral_client)

    @application.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        context = await _run_with_client(request, collect_nodes_status)
        return templates.TemplateResponse(request, "index.html", context)

    @application.get("/partials/nodos", response_class=HTMLResponse)
    async def partials_nodos(request: Request) -> HTMLResponse:
        context = await _run_with_client(request, collect_nodes_status)
        return templates.TemplateResponse(request, "_nodos.html", context)

    @application.get("/partials/registry", response_class=HTMLResponse)
    async def partials_registry(request: Request) -> HTMLResponse:
        base_url = _gateway_base_url() or _node_url(NODE_MAP["central"])
        target_url = f"{base_url}/api/v1/registry"
        registry_res = await _run_with_client(request, lambda client: _fetch_json(client, target_url))
        context = {
            "ok": registry_res["ok"],
            "target_url": target_url,
            "status_code": registry_res["status_code"],
            "detail": registry_res.get("detail"),
            "data": registry_res.get("data", {}),
        }
        return templates.TemplateResponse(request, "_registry.html", context)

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
        return templates.TemplateResponse(request, "_resultado_m3.html", result)

    @application.post("/acciones/avanzar-estado", response_class=HTMLResponse)
    async def accion_avanzar_estado(
        request: Request,
        tracking_code: str = Form(...),
        nuevo_estado: str = Form(...),
        version_esperada: int = Form(...),
        actor_rol: str = Form("OPERADOR"),
        ultima_ubicacion: str = Form(""),
    ) -> HTMLResponse:
        central_url = _node_url(NODE_MAP["central"])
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
        return templates.TemplateResponse(request, "_resultado_m3.html", context)

    @application.post("/acciones/probar-concurrencia", response_class=HTMLResponse)
    async def accion_probar_concurrencia(
        request: Request,
        tracking_code: str = Form(...),
        nuevo_estado: str = Form("DESPACHADO_TIENDA"),
        version_esperada: int = Form(1),
    ) -> HTMLResponse:
        central_url = _node_url(NODE_MAP["central"])
        code = tracking_code.strip()

        async def _call(client: httpx.AsyncClient) -> list[dict[str, object]]:
            return list(
                await asyncio.gather(
                    _patch_estado(client, central_url, code, nuevo_estado.strip(), version_esperada, "TIENDA", "Depósito Origen"),
                    _patch_estado(client, central_url, code, nuevo_estado.strip(), version_esperada, "CHOFER", "Plataforma Carga"),
                )
            )

        resultados = await _run_with_client(request, _call)
        return templates.TemplateResponse(
            request,
            "_concurrencia.html",
            {"tracking_code": code, "version_esperada": version_esperada, "resultados": resultados},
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

        async def _call(client: httpx.AsyncClient) -> tuple[dict[str, object], dict[str, object]]:
            central_res, replica_res = await asyncio.gather(
                _fetch_json(client, f"{central_url}/api/v1/envios/{code}"),
                _fetch_json(client, f"{store_url}/replica/tracking/{code}"),
            )
            return central_res, replica_res

        central_res, replica_res = await _run_with_client(request, _call)
        return templates.TemplateResponse(
            request,
            "_tracking.html",
            {
                "tracking_code": code,
                "store_label": spec.label,
                "central_res": central_res,
                "replica_res": replica_res,
            },
        )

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

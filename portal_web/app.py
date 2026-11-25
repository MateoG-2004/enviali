"""Portal Web Público de Enviali (Módulo 2 — FastAPI + Jinja2 + HTMX)."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import socket
import time

from fastapi import FastAPI, Request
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
    NodeSpec("central", "Nodo Central", "Tarifas y coordinación", "CENTRAL_API_URL", "http://central:8000", "tarifas_count", "tarifas"),
    NodeSpec("tienda-1", "Tienda 1", "E-commerce Indumentaria", "TIENDA1_API_URL", "http://tienda-1:8000", "productos_count", "productos"),
    NodeSpec("tienda-2", "Tienda 2", "E-commerce Alimentos", "TIENDA2_API_URL", "http://tienda-2:8000", "productos_count", "productos"),
)


def _node_url(spec: NodeSpec) -> str:
    raw = os.getenv(spec.env_var, "").strip()
    return (raw or spec.default_url).rstrip("/")


def _down_result(spec: NodeSpec, url: str, latency_ms: float, detail: str) -> dict[str, object]:
    return {
        "node_id": spec.node_id,
        "label": spec.label,
        "role": spec.role,
        "url": url,
        "status": "DOWN",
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
    return {
        "nodos": nodos,
        "up_count": up_count,
        "total_count": len(nodos),
        "checked_at": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
        "portal_hostname": socket.gethostname(),
    }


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

    application = FastAPI(title="Enviali - Portal Web Público", version="0.2.0", lifespan=lifespan)

    async def _render_context(request: Request) -> dict[str, object]:
        client: httpx.AsyncClient | None = getattr(request.app.state, "http_client", None)
        if client is not None:
            return await collect_nodes_status(client)
        async with httpx.AsyncClient(timeout=timeout_s) as ephemeral_client:
            return await collect_nodes_status(ephemeral_client)

    @application.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        context = await _render_context(request)
        return templates.TemplateResponse(request, "index.html", context)

    @application.get("/partials/nodos", response_class=HTMLResponse)
    async def partials_nodos(request: Request) -> HTMLResponse:
        context = await _render_context(request)
        return templates.TemplateResponse(request, "_nodos.html", context)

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

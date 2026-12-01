"""Tests de contratos OpenAPI, liveness/readiness y discovery client-side (M4)."""

import asyncio
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx
from redis.exceptions import RedisError
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app, resolve_central_url


class FakeDiscoveryRedis:
    """Stub asíncrono de Redis para probar discovery client-side y fallback."""

    def __init__(self, entries: dict[str, str] | None = None, fail: bool = False) -> None:
        self.entries = entries or {}
        self.fail = fail

    async def scan_iter(self, match: str = "*"):
        if self.fail:
            raise RedisError("redis unreachable")
        prefix = match.rstrip("*")
        for key in list(self.entries.keys()):
            if key.startswith(prefix):
                yield key

    async def get(self, key: str) -> str | None:
        return self.entries.get(key)


def test_health_live_and_ready_separation(tmp_path: Path) -> None:
    """/health/live responde 200 aunque falle SQLite, mientras /health/ready responde 503."""
    application = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "m4_live.db"),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
    )
    with TestClient(application) as client:
        assert client.get("/health/live").json()["status"] == "alive"
        assert client.get("/health/ready").json()["status"] == "ready"

        with application.state.engine.begin() as conn:
            conn.execute(text("DROP TABLE productos"))

        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503


def test_resolve_central_url_and_fallback() -> None:
    """Descubre la URL activa en Redis y cae a fallback si Redis está vacío o falla."""
    fake_ok = FakeDiscoveryRedis(
        {
            "enviali:registry:central:c1": json.dumps(
                {"service": "central", "status": "ready", "url": "http://central-discovered:8000"}
            )
        }
    )
    url, source = asyncio.run(
        resolve_central_url("http://central:8000", "redis://redis:6379/0", True, fake_ok)
    )
    assert url == "http://central-discovered:8000"
    assert source == "redis_registry"

    url_empty, src_empty = asyncio.run(
        resolve_central_url("http://central:8000", "redis://redis:6379/0", True, FakeDiscoveryRedis())
    )
    assert url_empty == "http://central:8000"
    assert src_empty == "fallback_config"

    url_fail, src_fail = asyncio.run(
        resolve_central_url("http://central:8000", "redis://redis:6379/0", True, FakeDiscoveryRedis(fail=True))
    )
    assert url_fail == "http://central:8000"
    assert src_fail == "fallback_config"


def test_checkout_uses_discovered_central_url(tmp_path: Path) -> None:
    """POST /checkout usa la URL de central descubierta desde Redis Registry con JWT."""
    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(f"{request.url.host}:{request.url.port}")
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(
                200,
                json={"access_token": "tok-disc", "token_type": "bearer", "expires_in": 3600},
            )
        if request.url.path == "/api/v1/cotizar":
            return httpx.Response(200, json={"zona_codigo": 1, "costo_total": 3500.0})
        if request.url.path == "/api/v1/envios":
            assert request.headers.get("authorization") == "Bearer tok-disc"
            return httpx.Response(
                201,
                json={
                    "tracking_code": "ENV-M4DISC01",
                    "otp_pin": "9876",
                    "estado": "CREADO",
                    "version": 1,
                    "costo_total": 3500.0,
                    "ultima_ubicacion": "Depósito Tienda 1",
                },
            )
        return httpx.Response(404)

    fake_reg = FakeDiscoveryRedis(
        {"enviali:registry:central:c1": json.dumps({"status": "ready", "url": "http://central-m4:8000"})}
    )
    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "m4_disc.db"),
        central_api_url="http://central-fallback:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        discovery_enabled=True,
        registry_client=fake_reg,
        enable_startup_reconcile=False,
    )
    with TestClient(app) as client:
        resp = client.post(
            "/checkout",
            json={
                "producto_sku": "IND-REM-001",
                "cantidad": 1,
                "zona_codigo": 1,
                "comprador_email": "mateo@enviali.test",
                "direccion_destino": "Av. Colón 1200",
            },
        )
    assert resp.status_code == 201
    assert resp.json()["discovery_source"] == "redis_registry"
    assert seen_hosts == ["central-m4:8000", "central-m4:8000", "central-m4:8000"]


def test_openapi_contract_and_422_validation(tmp_path: Path) -> None:
    """Valida esquema OpenAPI 0.6.0, coincidencia con contracts/ y rechazo 422."""
    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "m4_openapi.db"),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
    )
    schema = app.openapi()
    assert schema["info"]["version"] == "0.6.0"
    for path in (
        "/health/live",
        "/health/ready",
        "/productos",
        "/checkout",
        "/replica/tracking/{tracking_code}",
        "/replica/reconciliar",
        "/failover/status",
        "/resiliencia/circuit-breaker",
    ):
        assert path in schema["paths"]

    parents = Path(__file__).resolve().parents
    if len(parents) > 3:
        contract_file = parents[3] / "contracts" / "ecommerce-openapi.json"
        if contract_file.exists():
            expected = json.loads(contract_file.read_text(encoding="utf-8"))
            assert schema == expected

    with TestClient(app) as client:
        bad = client.post(
            "/checkout",
            json={"producto_sku": "IND-REM-001", "cantidad": 0, "zona_codigo": 9, "comprador_email": "a", "direccion_destino": "x"},
        )
        assert bad.status_code == 422

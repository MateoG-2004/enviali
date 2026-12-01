"""Tests de contratos OpenAPI, liveness/readiness y Service Registry para Central (M4)."""

import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from redis.exceptions import RedisError
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


class FakeRegistryRedis:
    """Stub asíncrono mínimo de Redis para probar SCAN + TTL sin servidor externo."""

    def __init__(self, entries: dict[str, tuple[str, int]] | None = None, fail: bool = False) -> None:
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
        item = self.entries.get(key)
        return item[0] if item else None

    async def ttl(self, key: str) -> int:
        item = self.entries.get(key)
        return item[1] if item else -2


def test_health_live_and_ready_separation(tmp_path: Path) -> None:
    """/health/live responde 200 aunque falle la BD, mientras /health/ready responde 503."""
    db_url = f"sqlite:///{tmp_path / 'central_m4.db'}"
    application = create_app(db_url, enable_registry_heartbeat=False)

    with TestClient(application) as client:
        assert client.get("/health/live").json()["status"] == "alive"
        ready_ok = client.get("/health/ready")
        assert ready_ok.status_code == 200
        assert ready_ok.json()["status"] == "ready"

        with application.state.engine.begin() as conn:
            conn.execute(text("DROP TABLE tarifas_zona"))

        live_still_up = client.get("/health/live")
        assert live_still_up.status_code == 200
        assert live_still_up.json()["status"] == "alive"
        assert client.get("/health/ready").status_code == 503


def test_registry_list_discovery_and_503_on_redis_failure(tmp_path: Path) -> None:
    """Verifica /api/v1/registry, /api/v1/registry/{service} y degradación 503 si Redis cae."""
    entries = {
        "enviali:registry:central:ctr-1": (
            json.dumps(
                {
                    "service": "central",
                    "instance_id": "ctr-1",
                    "url": "http://central:8000",
                    "gateway_path": "/api/v1",
                    "docs_url": "/docs",
                    "status": "ready",
                    "version": "0.4.0",
                    "metadata": {"role": "central-core"},
                    "registered_at": "2026-11-29T20:00:00+00:00",
                    "last_heartbeat": "2026-11-29T20:00:05+00:00",
                }
            ),
            12,
        ),
        "enviali:registry:tienda-1:t1-ctr": (
            json.dumps(
                {
                    "service": "tienda-1",
                    "instance_id": "t1-ctr",
                    "url": "http://tienda-1:8000",
                    "gateway_path": "/tienda-1",
                    "docs_url": "/tienda-1/docs",
                    "status": "ready",
                    "version": "0.4.0",
                    "metadata": {"rubro": "indumentaria"},
                    "registered_at": "2026-11-29T20:00:00+00:00",
                    "last_heartbeat": "2026-11-29T20:00:05+00:00",
                }
            ),
            14,
        ),
    }
    app = create_app(
        f"sqlite:///{tmp_path / 'reg_ok.db'}",
        enable_registry_heartbeat=False,
        registry_client=FakeRegistryRedis(entries),
    )
    with TestClient(app) as client:
        all_reg = client.get("/api/v1/registry")
        assert all_reg.status_code == 200
        body = all_reg.json()
        assert body["source"] == "redis_registry"
        assert body["total"] == 2
        assert body["services"][0]["ttl_seconds"] == 12

        only_central = client.get("/api/v1/registry/central")
        assert only_central.status_code == 200
        assert only_central.json()["total"] == 1
        assert only_central.json()["instances"][0]["url"] == "http://central:8000"

        assert client.get("/api/v1/registry/inexistente").status_code == 404

    app_down = create_app(
        f"sqlite:///{tmp_path / 'reg_fail.db'}",
        enable_registry_heartbeat=False,
        registry_client=FakeRegistryRedis(fail=True),
    )
    with TestClient(app_down) as client_down:
        assert client_down.get("/api/v1/registry").status_code == 503


def test_openapi_contract_and_strict_422_validation(tmp_path: Path) -> None:
    """Valida esquema OpenAPI 0.6.0, coincidencia con contracts/, HTTPBearer y rechazo 422 estricto."""
    app = create_app(f"sqlite:///{tmp_path / 'openapi.db'}", enable_registry_heartbeat=False)
    schema = app.openapi()
    assert schema["info"]["version"] == "0.6.0"
    for path in (
        "/health/live",
        "/health/ready",
        "/api/v1/auth/login",
        "/api/v1/auth/me",
        "/api/v1/auth/usuarios",
        "/api/v1/cotizar",
        "/api/v1/envios",
        "/api/v1/envios/{tracking_code}/entregar",
        "/api/v1/registry",
        "/api/v1/resiliencia/cache",
    ):
        assert path in schema["paths"]

    security_schemes = schema.get("components", {}).get("securitySchemes", {})
    assert "HTTPBearer" in security_schemes

    parents = Path(__file__).resolve().parents
    if len(parents) > 3:
        contract_file = parents[3] / "contracts" / "central-openapi.json"
        if contract_file.exists():
            expected = json.loads(contract_file.read_text(encoding="utf-8"))
            assert schema == expected

    with TestClient(app) as client:
        bad = client.post(
            "/api/v1/cotizar",
            json={"largo_cm": -5, "ancho_cm": 10, "alto_cm": 10, "peso_real_kg": 1, "zona_codigo": 9},
        )
        assert bad.status_code == 422

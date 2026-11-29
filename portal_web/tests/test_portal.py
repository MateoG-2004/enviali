"""Tests de integración SSR y flujo M3 para portal_web."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


def _mock_client(central_up: bool = True) -> httpx.AsyncClient:
    patch_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal patch_calls
        url = str(request.url)
        if url.startswith("http://central:8000"):
            if not central_up:
                raise httpx.ConnectError("connection refused", request=request)
            if request.url.path == "/health":
                return httpx.Response(
                    200,
                    json={
                        "status": "ok",
                        "service": "central",
                        "hostname": "central-ctr",
                        "db_engine": "postgresql",
                        "tarifas_count": 3,
                    },
                )
            if request.url.path.endswith("/estado") and request.method == "PATCH":
                patch_calls += 1
                if patch_calls == 1:
                    return httpx.Response(
                        200,
                        json={
                            "tracking_code": "ENV-ABC12345",
                            "estado": "DESPACHADO_TIENDA",
                            "version": 2,
                            "ultima_ubicacion": "Depósito Origen",
                            "evento_publicado": True,
                        },
                    )
                return httpx.Response(
                    409,
                    json={
                        "detail": {
                            "error": "version_conflict",
                            "version_esperada": 1,
                            "version_actual": 2,
                        }
                    },
                )
            if request.url.path == "/api/v1/envios/ENV-ABC12345":
                return httpx.Response(
                    200,
                    json={
                        "tracking_code": "ENV-ABC12345",
                        "estado": "DESPACHADO_TIENDA",
                        "version": 2,
                        "ultima_ubicacion": "Depósito Origen",
                    },
                )
            if request.url.path == "/api/v1/registry":
                return httpx.Response(
                    200,
                    json={
                        "source": "redis_registry",
                        "total": 2,
                        "services": [
                            {
                                "service": "central",
                                "instance_id": "central-ctr",
                                "url": "http://central:8000",
                                "gateway_path": "/api/v1",
                                "status": "ready",
                                "ttl_seconds": 13,
                                "version": "0.4.0",
                            },
                            {
                                "service": "tienda-1",
                                "instance_id": "tienda1-ctr",
                                "url": "http://tienda-1:8000",
                                "gateway_path": "/tienda-1",
                                "status": "ready",
                                "ttl_seconds": 14,
                                "version": "0.4.0",
                            },
                        ],
                    },
                )
        if url.startswith("http://gateway"):
            if request.url.path == "/api/v1/registry":
                return httpx.Response(
                    200,
                    json={
                        "source": "redis_registry",
                        "total": 1,
                        "services": [
                            {
                                "service": "central",
                                "instance_id": "gw-central",
                                "url": "http://central:8000",
                                "gateway_path": "/api/v1",
                                "status": "ready",
                                "ttl_seconds": 15,
                                "version": "0.4.0",
                            }
                        ],
                    },
                )
        if url.startswith("http://tienda-1:8000"):
            if request.url.path == "/health":
                return httpx.Response(
                    200,
                    json={
                        "status": "ok",
                        "service": "tienda-1",
                        "hostname": "tienda1-ctr",
                        "db_engine": "sqlite",
                        "productos_count": 2,
                    },
                )
            if request.url.path == "/checkout" and request.method == "POST":
                return httpx.Response(
                    201,
                    json={
                        "orden_id": 1,
                        "store_id": "tienda-1",
                        "tracking_code": "ENV-ABC12345",
                        "otp_pin": "1234",
                        "estado": "CREADO",
                        "version": 1,
                        "total_productos": 18500.0,
                        "costo_envio": 4812.5,
                        "total_general": 23312.5,
                    },
                )
            if request.url.path == "/replica/tracking/ENV-ABC12345":
                return httpx.Response(
                    200,
                    json={
                        "source": "sqlite_replica",
                        "store_id": "tienda-1",
                        "tracking_code": "ENV-ABC12345",
                        "estado_actual": "DESPACHADO_TIENDA",
                        "version_central": 2,
                        "ultima_ubicacion": "Depósito Origen",
                        "ultimo_event_id": "ev-999",
                    },
                )
        if url.startswith("http://tienda-2:8000"):
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "service": "tienda-2",
                    "hostname": "tienda2-ctr",
                    "db_engine": "sqlite",
                    "productos_count": 2,
                },
            )
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_portal_health() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["service"] == "portal-web"


def test_index_muestra_todos_los_nodos_up() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        resp = client.get("/")
    assert resp.status_code == 200
    body = resp.text
    assert "Nodos operativos: 3 / 3" in body
    assert "central-ctr" in body
    assert "postgresql" in body
    assert "3 tarifas" in body
    assert "tienda1-ctr" in body
    assert "tienda2-ctr" in body


def test_degradacion_limpia_cuando_central_esta_caido() -> None:
    app = create_app(http_client=_mock_client(central_up=False))
    with TestClient(app) as client:
        index_resp = client.get("/")
        partial_resp = client.get("/partials/nodos")
    assert index_resp.status_code == 200
    assert partial_resp.status_code == 200
    body = partial_resp.text
    assert "Nodos operativos: 2 / 3" in body
    assert "DOWN" in body
    assert "ConnectError" in body
    assert "tienda1-ctr" in body
    assert "tienda2-ctr" in body


def test_checkout_exitoso_via_portal() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        resp = client.post(
            "/acciones/checkout",
            data={
                "store_id": "tienda-1",
                "producto_sku": "IND-REM-001",
                "cantidad": "1",
                "zona_codigo": "2",
                "comprador_email": "ana@test.com",
                "direccion_destino": "Av. Colón 500",
            },
        )
    assert resp.status_code == 200
    assert "ENV-ABC12345" in resp.text
    assert "1234" in resp.text
    assert "201 Created" in resp.text


def test_probar_concurrencia_muestra_200_y_409() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        resp = client.post(
            "/acciones/probar-concurrencia",
            data={
                "tracking_code": "ENV-ABC12345",
                "nuevo_estado": "DESPACHADO_TIENDA",
                "version_esperada": "1",
            },
        )
    assert resp.status_code == 200
    assert "200 OK" in resp.text
    assert "409 Conflict" in resp.text
    assert "version_conflict" in resp.text


def test_tracking_mantiene_replica_sqlite_cuando_central_cae() -> None:
    app = create_app(http_client=_mock_client(central_up=False))
    with TestClient(app) as client:
        resp = client.get("/partials/tracking?tracking_code=ENV-ABC12345&store_id=tienda-1")
    assert resp.status_code == 200
    assert "DOWN / No disponible" in resp.text
    assert "sqlite_replica" in resp.text
    assert "DESPACHADO_TIENDA" in resp.text


def test_partials_registry_muestra_instancias_y_degrada_en_200(monkeypatch) -> None:
    monkeypatch.delenv("GATEWAY_URL", raising=False)
    app_ok = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app_ok) as client:
        resp = client.get("/partials/registry")
    assert resp.status_code == 200
    assert "central-ctr" in resp.text
    assert "tienda1-ctr" in resp.text
    assert "13 s" in resp.text

    app_down = create_app(http_client=_mock_client(central_up=False))
    with TestClient(app_down) as client_down:
        resp_down = client_down.get("/partials/registry")
    assert resp_down.status_code == 200
    assert "Degradado" in resp_down.text


def test_partials_registry_usa_gateway_url_cuando_esta_configurada(monkeypatch) -> None:
    monkeypatch.setenv("GATEWAY_URL", "http://gateway")
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        resp = client.get("/partials/registry")
    assert resp.status_code == 200
    assert "http://gateway/api/v1/registry" in resp.text
    assert "gw-central" in resp.text

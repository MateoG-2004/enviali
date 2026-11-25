"""Tests de integración SSR y degradación controlada para portal_web."""

from fastapi.testclient import TestClient
import httpx

from app import create_app


def _mock_client(central_up: bool = True) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("http://central:8000"):
            if not central_up:
                raise httpx.ConnectError("connection refused", request=request)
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
        if url.startswith("http://tienda-1:8000"):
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

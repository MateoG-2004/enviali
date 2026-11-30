"""Tests de autenticación JWT cliente, TLS CA, reconciliación post-fallo y failover (M5)."""

from pathlib import Path
import ssl
import subprocess
import sys

from fastapi.testclient import TestClient
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import apply_tracking_event, build_tls_verify, create_app


def test_jwt_cache_y_auto_refresh_en_401(tmp_path: Path) -> None:
    """Reutiliza el JWT en memoria y lo renueva automáticamente si Central responde 401."""
    login_calls = 0
    envio_calls = 0
    expire_once = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal login_calls, envio_calls, expire_once
        if request.url.path == "/api/v1/auth/login":
            login_calls += 1
            return httpx.Response(
                200,
                json={"access_token": f"tok-{login_calls}", "token_type": "bearer", "expires_in": 3600},
            )
        if request.url.path == "/api/v1/cotizar":
            return httpx.Response(200, json={"zona_codigo": 1, "costo_total": 3500.0})
        if request.url.path == "/api/v1/envios":
            envio_calls += 1
            auth = request.headers.get("authorization")
            if expire_once and auth == "Bearer tok-1":
                return httpx.Response(401, json={"detail": "token expired"})
            return httpx.Response(
                201,
                json={
                    "tracking_code": f"ENV-JWT00{envio_calls}",
                    "otp_pin": "1122",
                    "estado": "CREADO",
                    "version": 1,
                    "costo_total": 3500.0,
                    "ultima_ubicacion": "Depósito Tienda 1",
                },
            )
        return httpx.Response(404)

    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "t1_jwt.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
    )
    payload = {
        "producto_sku": "IND-REM-001",
        "cantidad": 1,
        "zona_codigo": 1,
        "comprador_email": "ana@enviali.test",
        "direccion_destino": "Av. Colón 500",
    }

    with TestClient(app) as client:
        assert client.post("/checkout", json=payload).status_code == 201
        assert client.post("/checkout", json=payload).status_code == 201
        assert login_calls == 1  # segundo checkout usa caché

        expire_once = True
        r3 = client.post("/checkout", json=payload)
        assert r3.status_code == 201
        assert login_calls == 2  # renovó automáticamente tras 401


def test_checkout_falla_503_si_login_falla_sin_tocar_stock(tmp_path: Path) -> None:
    """Si falla /api/v1/auth/login en Central, checkout responde 503 sin alterar stock local."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/cotizar":
            return httpx.Response(200, json={"zona_codigo": 1, "costo_total": 3500.0})
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(401, json={"detail": "invalid credentials"})
        return httpx.Response(404)

    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "t1_authfail.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
    )
    with TestClient(app) as client:
        stock_antes = next(p["stock"] for p in client.get("/productos").json() if p["sku"] == "IND-REM-001")
        resp = client.post(
            "/checkout",
            json={
                "producto_sku": "IND-REM-001",
                "cantidad": 2,
                "zona_codigo": 1,
                "comprador_email": "ana@enviali.test",
                "direccion_destino": "Av. Colón 500",
            },
        )
        assert resp.status_code == 503
        stock_despues = next(p["stock"] for p in client.get("/productos").json() if p["sku"] == "IND-REM-001")
        assert stock_despues == stock_antes
        assert client.get("/ordenes").json() == []


def test_reconciliar_replicas_post_fallo_y_error_503(tmp_path: Path) -> None:
    """POST /replica/reconciliar sincroniza versiones faltantes de forma idempotente."""
    central_down = False

    def handler(request: httpx.Request) -> httpx.Response:
        if central_down:
            raise httpx.ConnectError("central stopped", request=request)
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(200, json={"access_token": "tok-rec", "token_type": "bearer", "expires_in": 3600})
        if request.url.path == "/api/v1/envios":
            assert request.headers.get("authorization") == "Bearer tok-rec"
            return httpx.Response(
                200,
                json=[
                    {
                        "tracking_code": "ENV-REC01",
                        "tienda_id": "tienda-1",
                        "estado": "EN_TRANSITO",
                        "version": 3,
                        "ultima_ubicacion": "Depósito Central",
                        "updated_at": "2026-11-30T19:00:00+00:00",
                    },
                    {
                        "tracking_code": "ENV-OTRA01",
                        "tienda_id": "tienda-2",
                        "estado": "CREADO",
                        "version": 1,
                        "ultima_ubicacion": "Depósito Tienda 2",
                        "updated_at": "2026-11-30T19:00:00+00:00",
                    },
                ],
            )
        return httpx.Response(404)

    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "t1_reconcile.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
    )

    with TestClient(app) as client:
        assert apply_tracking_event(
            app.state.session_factory,
            "tienda-1",
            {
                "event_id": "e1",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-REC01",
                "estado": "CREADO",
                "version": 1,
                "ultima_ubicacion": "Depósito Tienda 1",
            },
        )

        rec1 = client.post("/replica/reconciliar")
        assert rec1.status_code == 200
        body1 = rec1.json()
        assert body1["replicas_actualizadas"] == 1
        assert body1["replicas_omitidas"] == 1

        rep = client.get("/replica/tracking/ENV-REC01").json()
        assert rep["estado_actual"] == "EN_TRANSITO"
        assert rep["version_central"] == 3

        # Idempotente en segunda ejecución
        rec2 = client.post("/replica/reconciliar")
        assert rec2.status_code == 200
        assert rec2.json()["replicas_actualizadas"] == 0
        assert rec2.json()["replicas_omitidas"] == 2

        central_down = True
        assert client.post("/replica/reconciliar").status_code == 503


def test_failover_status_normal_y_degradado(tmp_path: Path) -> None:
    """GET /failover/status siempre responde 200 indicando normal o failover_sqlite."""
    central_up = True

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health/ready":
            if central_up:
                return httpx.Response(200, json={"status": "ready"})
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(404)

    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "t1_failover.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
    )
    with TestClient(app) as client:
        apply_tracking_event(
            app.state.session_factory,
            "tienda-1",
            {
                "event_id": "ev-fail-1",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-FAIL01",
                "estado": "DESPACHADO_TIENDA",
                "version": 2,
                "ultima_ubicacion": "Sucursal Córdoba",
            },
        )

        ok = client.get("/failover/status")
        assert ok.status_code == 200
        assert ok.json()["central_available"] is True
        assert ok.json()["failover_active"] is False
        assert ok.json()["mode"] == "normal"
        assert ok.json()["replicas_disponibles"] == 1

        central_up = False
        down = client.get("/failover/status")
        assert down.status_code == 200
        assert down.json()["central_available"] is False
        assert down.json()["failover_active"] is True
        assert down.json()["mode"] == "failover_sqlite"
        assert down.json()["replicas_disponibles"] == 1


def test_build_tls_verify_con_ca_real(tmp_path: Path) -> None:
    """Verifica que build_tls_verify cargue un SSLContext real cuando existe el PEM de la CA."""
    assert build_tls_verify(None) is True
    assert build_tls_verify(str(tmp_path / "inexistente.crt")) is True

    key_path = tmp_path / "ca.key"
    crt_path = tmp_path / "ca.crt"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key_path),
            "-out",
            str(crt_path),
            "-days",
            "1",
            "-subj",
            "/CN=Enviali Test CA",
        ],
        check=True,
        capture_output=True,
    )
    ctx = build_tls_verify(str(crt_path))
    assert isinstance(ctx, ssl.SSLContext)

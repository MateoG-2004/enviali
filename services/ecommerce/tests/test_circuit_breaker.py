"""Tests de Circuit Breaker (pybreaker), Retry exponencial y fallback SQLite en ecommerce (M6)."""

from pathlib import Path
import sys
import time

from fastapi.testclient import TestClient
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import apply_tracking_event, create_app

CHECKOUT_PAYLOAD = {
    "producto_sku": "IND-REM-001",
    "cantidad": 1,
    "zona_codigo": 1,
    "comprador_email": "cb@enviali.test",
    "direccion_destino": "Av. Colón 900",
}


def test_retry_backoff_recupera_fallos_transitorios_sin_abrir_circuit_breaker(tmp_path: Path) -> None:
    """Reintenta fallos transitorios (ConnectError / 503) y recupera sin incrementar fail_counter."""
    cotizar_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal cotizar_attempts
        if request.url.path == "/api/v1/cotizar":
            cotizar_attempts += 1
            if cotizar_attempts == 1:
                raise httpx.ConnectError("transient network error", request=request)
            if cotizar_attempts == 2:
                return httpx.Response(503, json={"detail": "upstream busy"})
            return httpx.Response(200, json={"zona_codigo": 1, "costo_total": 3500.0})
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(200, json={"access_token": "tok-cb", "token_type": "bearer", "expires_in": 3600})
        if request.url.path == "/api/v1/envios":
            return httpx.Response(
                201,
                json={
                    "tracking_code": "ENV-RETRY1",
                    "otp_pin": "1234",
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
        str(tmp_path / "cb_retry.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
        cb_fail_max=3,
        cb_reset_timeout=15,
        retry_max_attempts=2,
        retry_backoff_seconds=0.01,
    )
    with TestClient(app) as client:
        resp = client.post("/checkout", json=CHECKOUT_PAYLOAD)
        assert resp.status_code == 201
        assert cotizar_attempts == 3
        cb = client.get("/resiliencia/circuit-breaker").json()
        assert cb["state"] == "closed"
        assert cb["fail_counter"] == 0
        assert cb["opened_count"] == 0


def test_circuit_breaker_abre_fail_fast_y_mantiene_fallback_sqlite(tmp_path: Path) -> None:
    """Al alcanzar fail_max abre el circuito, evita red en llamadas posteriores y mantiene SQLite 200."""
    http_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        if request.url.path == "/health/ready":
            raise httpx.ConnectError("central stopped", request=request)
        http_calls += 1
        raise httpx.ConnectError("central stopped", request=request)

    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "cb_open.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
        cb_fail_max=2,
        cb_reset_timeout=30,
        retry_max_attempts=1,
        retry_backoff_seconds=0.01,
    )
    with TestClient(app) as client:
        apply_tracking_event(
            app.state.session_factory,
            "tienda-1",
            {
                "event_id": "ev-cb-1",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-CB01",
                "estado": "EN_TRANSITO",
                "version": 2,
                "ultima_ubicacion": "Hub Córdoba",
            },
        )
        stock_antes = next(p["stock"] for p in client.get("/productos").json() if p["sku"] == "IND-REM-001")

        # 2 fallos consecutivos (cada uno con 1 reintento = 4 llamadas reales) -> abre el circuito
        assert client.post("/checkout", json=CHECKOUT_PAYLOAD).status_code == 503
        assert client.post("/checkout", json=CHECKOUT_PAYLOAD).status_code == 503
        assert http_calls == 4

        cb_open = client.get("/resiliencia/circuit-breaker").json()
        assert cb_open["state"] == "open"
        assert cb_open["opened_count"] == 1
        assert cb_open["fail_counter"] == 2

        # 3er checkout corta fail-fast sin tocar red ni stock local
        calls_before_fast_fail = http_calls
        fast_fail = client.post("/checkout", json=CHECKOUT_PAYLOAD)
        assert fast_fail.status_code == 503
        assert "circuit_breaker_open" in str(fast_fail.json()["detail"])
        assert http_calls == calls_before_fast_fail

        stock_despues = next(p["stock"] for p in client.get("/productos").json() if p["sku"] == "IND-REM-001")
        assert stock_despues == stock_antes
        assert client.get("/ordenes").json() == []

        # Réplica SQLite local y /failover/status siguen operativos
        rep = client.get("/replica/tracking/ENV-CB01")
        assert rep.status_code == 200
        assert rep.json()["estado_actual"] == "EN_TRANSITO"

        failover = client.get("/failover/status").json()
        assert failover["failover_active"] is True
        assert failover["circuit_breaker"]["state"] == "open"
        assert failover["circuit_breaker"]["opened_count"] == 1


def test_circuit_breaker_half_open_y_recuperacion_a_closed(tmp_path: Path) -> None:
    """Transiciona OPEN -> HALF-OPEN tras reset_timeout, reabre si falla y cierra si recupera."""
    central_up = False

    def handler(request: httpx.Request) -> httpx.Response:
        if not central_up:
            return httpx.Response(503, json={"detail": "down"})
        if request.url.path == "/api/v1/cotizar":
            return httpx.Response(200, json={"zona_codigo": 1, "costo_total": 3500.0})
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(200, json={"access_token": "tok-rec", "token_type": "bearer", "expires_in": 3600})
        if request.url.path == "/api/v1/envios":
            return httpx.Response(
                201,
                json={
                    "tracking_code": "ENV-RECOVER1",
                    "otp_pin": "5566",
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
        str(tmp_path / "cb_half.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
        cb_fail_max=2,
        cb_reset_timeout=1,
        retry_max_attempts=0,
        retry_backoff_seconds=0.0,
    )
    with TestClient(app) as client:
        assert client.post("/checkout", json=CHECKOUT_PAYLOAD).status_code == 503
        assert client.post("/checkout", json=CHECKOUT_PAYLOAD).status_code == 503
        assert client.get("/resiliencia/circuit-breaker").json()["state"] == "open"

        # Expira timeout pero Central sigue caído -> prueba half-open falla y reabre (opened_count=2)
        time.sleep(1.1)
        assert client.post("/checkout", json=CHECKOUT_PAYLOAD).status_code == 503
        cb_reopened = client.get("/resiliencia/circuit-breaker").json()
        assert cb_reopened["state"] == "open"
        assert cb_reopened["opened_count"] == 2

        # Expira timeout con Central recuperado -> half-open -> closed
        time.sleep(1.1)
        central_up = True
        ok = client.post("/checkout", json=CHECKOUT_PAYLOAD)
        assert ok.status_code == 201
        cb_closed = client.get("/resiliencia/circuit-breaker").json()
        assert cb_closed["state"] == "closed"
        assert cb_closed["fail_counter"] == 0
        assert cb_closed["opened_count"] == 2


def test_4xx_no_dispara_retry_ni_abre_circuit_breaker(tmp_path: Path) -> None:
    """Respuestas HTTP 4xx no reintentan ni incrementan fail_counter del Circuit Breaker."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(404, json={"detail": "zona no encontrada"})

    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "cb_4xx.db"),
        central_api_url="http://central:8000",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
        cb_fail_max=2,
        cb_reset_timeout=15,
        retry_max_attempts=2,
        retry_backoff_seconds=0.01,
    )
    with TestClient(app) as client:
        resp = client.post("/checkout", json=CHECKOUT_PAYLOAD)
        assert resp.status_code == 503
        assert attempts == 1
        cb = client.get("/resiliencia/circuit-breaker").json()
        assert cb["state"] == "closed"
        assert cb["fail_counter"] == 0

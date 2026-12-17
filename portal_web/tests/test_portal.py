"""Tests de integración SSR, roles RBAC y flujos M2–M5 para portal_web."""

import html
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


USERS_BY_EMAIL: dict[str, dict[str, object]] = {
    "admin@enviali.local": {
        "id": 1,
        "email": "admin@enviali.local",
        "nombre": "Administrador Enviali",
        "rol": "ADMIN",
        "tienda_id": None,
        "activo": True,
    },
    "tienda1@enviali.local": {
        "id": 2,
        "email": "tienda1@enviali.local",
        "nombre": "Tienda 1 Indumentaria",
        "rol": "TIENDA",
        "tienda_id": "tienda-1",
        "activo": True,
    },
    "tienda2@enviali.local": {
        "id": 3,
        "email": "tienda2@enviali.local",
        "nombre": "Tienda 2 Alimentos",
        "rol": "TIENDA",
        "tienda_id": "tienda-2",
        "activo": True,
    },
    "chofer@enviali.local": {
        "id": 4,
        "email": "chofer@enviali.local",
        "nombre": "Chofer Depósito y Ruta",
        "rol": "CHOFER",
        "tienda_id": None,
        "activo": True,
    },
}

TOKENS_TO_USERS: dict[str, dict[str, object]] = {
    f"tok-{u['rol'].lower()}-{u['tienda_id'] or 'all'}": u
    for u in USERS_BY_EMAIL.values()
}

PASSWORDS_BY_EMAIL: dict[str, str] = {
    "admin@enviali.local": "admin123",
    "tienda1@enviali.local": "tienda123",
    "tienda2@enviali.local": "tienda234",
    "chofer@enviali.local": "chofer123",
}


def _json_body(request: httpx.Request) -> dict[str, object]:
    if not request.content:
        return {}
    return json.loads(request.content.decode("utf-8"))


def _bearer_user(request: httpx.Request) -> dict[str, object] | None:
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth.removeprefix("Bearer ").strip()
    return TOKENS_TO_USERS.get(token)


def _mock_client(
    central_up: bool = True,
    tienda2_failover: bool = False,
    cb_state_t1: str = "closed",
    cb_state_t2: str = "open",
    cache_enabled: bool = True,
    cache_404: bool = False,
    cb_404: bool = False,
    central_replicas: int = 1,
) -> httpx.AsyncClient:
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

            if request.url.path == "/api/v1/auth/login" and request.method == "POST":
                body = _json_body(request)
                email = str(body.get("email", "")).strip()
                password = str(body.get("password", ""))
                user = USERS_BY_EMAIL.get(email)
                if not user or PASSWORDS_BY_EMAIL.get(email) != password:
                    return httpx.Response(401, json={"detail": "Credenciales inválidas"})
                token = f"tok-{str(user['rol']).lower()}-{user['tienda_id'] or 'all'}"
                return httpx.Response(
                    200,
                    json={
                        "access_token": token,
                        "token_type": "bearer",
                        "expires_in": 3600,
                        "user": user,
                    },
                )

            if request.url.path == "/api/v1/auth/me" and request.method == "GET":
                user = _bearer_user(request)
                if not user:
                    return httpx.Response(401, json={"detail": "No autenticado"})
                return httpx.Response(200, json=user)

            if request.url.path == "/api/v1/auth/usuarios" and request.method == "POST":
                user = _bearer_user(request)
                if not user:
                    return httpx.Response(401, json={"detail": "Token requerido"})
                if user["rol"] != "ADMIN":
                    return httpx.Response(403, json={"detail": "Requiere rol ADMIN"})
                body = _json_body(request)
                if body.get("rol") == "TIENDA" and not body.get("tienda_id"):
                    return httpx.Response(400, json={"detail": "tienda_id es obligatorio para el rol TIENDA"})
                return httpx.Response(
                    201,
                    json={
                        "id": 99,
                        "email": body.get("email"),
                        "nombre": body.get("nombre"),
                        "rol": body.get("rol"),
                        "tienda_id": body.get("tienda_id"),
                        "activo": True,
                    },
                )

            if request.url.path == "/api/v1/cotizar" and request.method == "POST":
                body = _json_body(request)
                peso_real = float(body.get("peso_real_kg", 1.0))
                zona = int(body.get("zona_codigo", 2))
                return httpx.Response(
                    200,
                    json={
                        "zona_codigo": zona,
                        "nombre_zona": f"Zona {zona}",
                        "multiplicador": 1.45,
                        "peso_real_kg": peso_real,
                        "peso_volumetrico_kg": 0.6,
                        "peso_facturable_kg": max(peso_real, 0.6),
                        "costo_total": 4812.5,
                    },
                )

            if request.url.path == "/api/v1/envios" and request.method == "GET":
                user = _bearer_user(request)
                if not user:
                    return httpx.Response(401, json={"detail": "Token requerido"})
                all_envios = [
                    {
                        "tracking_code": "ENV-ABC12345",
                        "tienda_id": "tienda-1",
                        "orden_externa_id": "101",
                        "estado": "CREADO",
                        "version": 1,
                        "ultima_ubicacion": "Tienda 1 Indumentaria",
                        "peso_facturable_kg": 1.5,
                        "costo_total": 4812.5,
                        "zona_codigo": 2,
                    },
                    {
                        "tracking_code": "ENV-PICKUP01",
                        "tienda_id": "tienda-1",
                        "orden_externa_id": "102",
                        "estado": "DESPACHADO_TIENDA",
                        "version": 2,
                        "ultima_ubicacion": "Despachado en Tienda 1",
                        "peso_facturable_kg": 2.0,
                        "costo_total": 5200.0,
                        "zona_codigo": 2,
                    },
                    {
                        "tracking_code": "ENV-ROUTE002",
                        "tienda_id": "tienda-2",
                        "orden_externa_id": "205",
                        "estado": "EN_TRANSITO",
                        "version": 3,
                        "ultima_ubicacion": "Depósito Central Enviali",
                        "peso_facturable_kg": 1.1,
                        "costo_total": 3900.0,
                        "zona_codigo": 1,
                    },
                ]
                if user["rol"] == "TIENDA":
                    all_envios = [e for e in all_envios if e["tienda_id"] == user["tienda_id"]]
                return httpx.Response(200, json=all_envios)

            if request.url.path.endswith("/entregar") and request.method == "POST":
                user = _bearer_user(request)
                if not user:
                    return httpx.Response(401, json={"detail": "Token requerido"})
                if user["rol"] not in {"CHOFER", "ADMIN"}:
                    return httpx.Response(403, json={"detail": "Rol no autorizado para entregar"})
                body = _json_body(request)
                if body.get("otp_pin") != "1234":
                    return httpx.Response(403, json={"detail": {"error": "otp_invalido", "message": "PIN incorrecto"}})
                code = request.url.path.split("/")[-2]
                return httpx.Response(
                    200,
                    json={
                        "tracking_code": code,
                        "estado": "ENTREGADO",
                        "version": int(body.get("version_esperada", 3)) + 1,
                        "ultima_ubicacion": body.get("ultima_ubicacion", "Entregado en destino"),
                        "evento_publicado": True,
                    },
                )

            if request.url.path.endswith("/estado") and request.method == "PATCH":
                # Keep concurrency check functional regardless of session while allowing auth failure test
                if request.headers.get("x-require-auth") == "1" and not _bearer_user(request):
                    return httpx.Response(401, json={"detail": "Token requerido"})
                if request.url.path == "/api/v1/envios/ENV-NOAUTH01/estado" and not _bearer_user(request):
                    return httpx.Response(401, json={"detail": "Autenticación requerida"})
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
                        "tienda_id": "tienda-1",
                        "estado": "DESPACHADO_TIENDA",
                        "version": 2,
                        "ultima_ubicacion": "Depósito Origen",
                        "peso_facturable_kg": 1.5,
                        "costo_total": 4812.5,
                        "zona_codigo": 2,
                    },
                )

            if request.url.path == "/api/v1/resiliencia/cache":
                if cache_404:
                    return httpx.Response(404, json={"detail": "Not Found"})
                return httpx.Response(
                    200,
                    json={
                        "enabled": cache_enabled,
                        "ttl_seconds": 60,
                        "hits": 18,
                        "misses": 6,
                        "hit_ratio": 0.75,
                        "invalidations": 2,
                        "instance_id": "central-ctr",
                    },
                )

            if request.url.path == "/api/v1/registry":
                if central_replicas > 1:
                    services = [
                        {
                            "service": "central",
                            "instance_id": f"central-r{i}",
                            "url": "https://gateway",
                            "gateway_path": "/api/v1",
                            "status": "ready",
                            "ttl_seconds": 13,
                            "version": "0.6.0",
                        }
                        for i in range(1, central_replicas + 1)
                    ]
                    services.append(
                        {
                            "service": "tienda-1",
                            "instance_id": "tienda1-ctr",
                            "url": "http://tienda-1:8000",
                            "gateway_path": "/tienda-1",
                            "status": "ready",
                            "ttl_seconds": 14,
                            "version": "0.6.0",
                        }
                    )
                    return httpx.Response(
                        200,
                        json={
                            "source": "redis_registry",
                            "total": len(services),
                            "services": services,
                        },
                    )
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
            if request.url.path == "/api/v1/resiliencia/cache":
                if not central_up:
                    return httpx.Response(503, json={"detail": "Central unavailable"})
                if cache_404:
                    return httpx.Response(404, json={"detail": "Not Found"})
                return httpx.Response(
                    200,
                    json={
                        "enabled": cache_enabled,
                        "ttl_seconds": 60,
                        "hits": 18,
                        "misses": 6,
                        "hit_ratio": 0.75,
                        "invalidations": 2,
                        "instance_id": "gw-central",
                    },
                )
            if request.url.path == "/tienda-1/resiliencia/circuit-breaker":
                if cb_404:
                    return httpx.Response(404, json={"detail": "Not Found"})
                return httpx.Response(
                    200,
                    json={
                        "store_id": "tienda-1",
                        "state": cb_state_t1,
                        "fail_counter": 0 if cb_state_t1 == "closed" else 2,
                        "fail_max": 3,
                        "reset_timeout_seconds": 15,
                        "retry_max_attempts": 2,
                        "opened_count": 0 if cb_state_t1 == "closed" else 1,
                    },
                )
            if request.url.path == "/tienda-2/resiliencia/circuit-breaker":
                if cb_404:
                    return httpx.Response(404, json={"detail": "Not Found"})
                return httpx.Response(
                    200,
                    json={
                        "store_id": "tienda-2",
                        "state": cb_state_t2,
                        "fail_counter": 0 if cb_state_t2 == "closed" else 3,
                        "fail_max": 3,
                        "reset_timeout_seconds": 15,
                        "retry_max_attempts": 2,
                        "opened_count": 0 if cb_state_t2 == "closed" else 1,
                    },
                )
            if request.url.path == "/api/v1/registry":
                if central_replicas > 1:
                    services = [
                        {
                            "service": "central",
                            "instance_id": f"central-r{i}",
                            "url": "https://gateway",
                            "gateway_path": "/api/v1",
                            "status": "ready",
                            "ttl_seconds": 15,
                            "version": "0.6.0",
                        }
                        for i in range(1, central_replicas + 1)
                    ]
                    services.append(
                        {
                            "service": "tienda-1",
                            "instance_id": "tienda1-ctr",
                            "url": "http://tienda-1:8000",
                            "gateway_path": "/tienda-1",
                            "status": "ready",
                            "ttl_seconds": 14,
                            "version": "0.6.0",
                        }
                    )
                    return httpx.Response(
                        200,
                        json={
                            "source": "redis_registry",
                            "total": len(services),
                            "services": services,
                        },
                    )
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
            if request.url.path == "/productos":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "sku": "IND-REM-001",
                            "nombre": "Remera Algodón Enviali",
                            "precio": 18500.0,
                            "largo_cm": 30.0,
                            "ancho_cm": 25.0,
                            "alto_cm": 4.0,
                            "peso_kg": 0.35,
                        }
                    ],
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
            if request.url.path == "/failover/status":
                return httpx.Response(
                    200,
                    json={
                        "store_id": "tienda-1",
                        "central_available": central_up,
                        "mode": "normal" if central_up else "failover_sqlite",
                        "discovery_source": "redis_registry" if central_up else "fallback_env",
                        "replicas_disponibles": 4,
                        "last_sync_at": "2026-11-30T20:10:00",
                        "detail": "Central operativo" if central_up else "Operando con SQLite local",
                        "circuit_breaker": {
                            "state": cb_state_t1,
                            "fail_counter": 0 if cb_state_t1 == "closed" else 2,
                            "fail_max": 3,
                        },
                    },
                )
            if request.url.path == "/resiliencia/circuit-breaker":
                if cb_404:
                    return httpx.Response(404, json={"detail": "Not Found"})
                return httpx.Response(
                    200,
                    json={
                        "store_id": "tienda-1",
                        "state": cb_state_t1,
                        "fail_counter": 0 if cb_state_t1 == "closed" else 2,
                        "fail_max": 3,
                        "reset_timeout_seconds": 15,
                        "retry_max_attempts": 2,
                        "opened_count": 0 if cb_state_t1 == "closed" else 1,
                    },
                )
            if request.url.path == "/replica/reconciliar" and request.method == "POST":
                if not central_up:
                    return httpx.Response(503, json={"detail": "Central no disponible para reconciliar"})
                return httpx.Response(
                    200,
                    json={
                        "replicas_actualizadas": 2,
                        "replicas_omitidas": 1,
                        "central_total": 3,
                    },
                )

        if url.startswith("http://tienda-2:8000"):
            if request.url.path == "/failover/status":
                mode = "failover_sqlite" if (tienda2_failover or not central_up) else "normal"
                return httpx.Response(
                    200,
                    json={
                        "store_id": "tienda-2",
                        "central_available": central_up and not tienda2_failover,
                        "mode": mode,
                        "discovery_source": "redis_registry" if mode == "normal" else "fallback_env",
                        "replicas_disponibles": 3,
                        "last_sync_at": "2026-11-30T20:11:00",
                        "detail": "Central operativo" if mode == "normal" else "Lectura en réplica local",
                        "circuit_breaker": {
                            "state": cb_state_t2,
                            "fail_counter": 0 if cb_state_t2 == "closed" else 3,
                            "fail_max": 3,
                        },
                    },
                )
            if request.url.path == "/resiliencia/circuit-breaker":
                if cb_404:
                    return httpx.Response(404, json={"detail": "Not Found"})
                return httpx.Response(
                    200,
                    json={
                        "store_id": "tienda-2",
                        "state": cb_state_t2,
                        "fail_counter": 0 if cb_state_t2 == "closed" else 3,
                        "fail_max": 3,
                        "reset_timeout_seconds": 15,
                        "retry_max_attempts": 2,
                        "opened_count": 0 if cb_state_t2 == "closed" else 1,
                    },
                )
            if request.url.path == "/replica/reconciliar" and request.method == "POST":
                if not central_up:
                    return httpx.Response(503, json={"detail": "Central no disponible"})
                return httpx.Response(
                    200,
                    json={
                        "replicas_actualizadas": 1,
                        "replicas_omitidas": 2,
                        "central_total": 3,
                    },
                )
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


# ---------------------------------------------------------------------------
# Tests M5: Estética cálida, segregación estricta de roles, JWT, OTP y Failover
# ---------------------------------------------------------------------------


def test_static_assets_and_warm_palette_tokens() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        tokens = client.get("/static/css/tokens.css")
        layout = client.get("/static/css/layout.css")
        components = client.get("/static/css/components.css")
        js = client.get("/static/js/portal.js")
        index = client.get("/")

    assert tokens.status_code == 200
    assert "#FAFAF7" in tokens.text
    assert "#F3F2EC" in tokens.text
    assert "#111110" in tokens.text
    assert "#1A1A18" in tokens.text
    for cold_hex in ("#F4F5F7", "#0D0F12", "#2563EB"):
        assert cold_hex not in tokens.text

    assert layout.status_code == 200
    assert "height: 32px;" in layout.text
    assert "blur(1.25px)" in layout.text

    assert components.status_code == 200
    assert js.status_code == 200
    assert index.status_code == 200
    assert index.text.count('id="theme-toggle"') == 1


def test_role_segregation_public_vs_tienda_vs_chofer_vs_admin() -> None:
    app = create_app(http_client=_mock_client(central_up=True))

    with TestClient(app) as pub:
        r_pub = pub.get("/")
        assert 'data-role-panel="track"' in r_pub.text
        assert 'data-role-panel="status"' in r_pub.text
        assert 'data-role-panel="store-shipments"' not in r_pub.text
        assert 'data-role-panel="driver-deliveries"' not in r_pub.text
        assert 'data-role-panel="admin-infra"' not in r_pub.text

    with TestClient(app) as tienda:
        login = tienda.post(
            "/acciones/login",
            data={"email": "tienda1@enviali.local", "password": "tienda123"},
        )
        assert login.status_code == 200
        assert login.headers.get("hx-redirect") == "/"
        assert "enviali_token" in tienda.cookies

        r_tienda = tienda.get("/")
        assert 'data-role-panel="store-shipments"' in r_tienda.text
        assert 'data-role-panel="store-new"' in r_tienda.text
        assert 'data-role-panel="store-replica"' in r_tienda.text
        assert 'data-role-panel="driver-deliveries"' not in r_tienda.text
        assert 'data-role-panel="admin-users"' not in r_tienda.text

    with TestClient(app) as chofer:
        chofer.post("/acciones/login", data={"email": "chofer@enviali.local", "password": "chofer123"})
        r_chofer = chofer.get("/")
        assert 'data-role-panel="driver-deliveries"' in r_chofer.text
        assert 'data-role-panel="driver-search"' in r_chofer.text
        assert 'data-role-panel="store-new"' not in r_chofer.text
        assert 'data-role-panel="admin-infra"' not in r_chofer.text

    with TestClient(app) as admin:
        admin.post("/acciones/login", data={"email": "admin@enviali.local", "password": "admin123"})
        r_admin = admin.get("/")
        assert 'data-role-panel="admin-shipments"' in r_admin.text
        assert 'data-role-panel="admin-infra"' in r_admin.text
        assert 'data-role-panel="admin-users"' in r_admin.text
        assert 'data-role-panel="store-new"' not in r_admin.text


def test_login_invalido_y_logout() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        bad = client.post(
            "/acciones/login",
            data={"email": "admin@enviali.local", "password": "wrong"},
        )
        assert bad.status_code == 200
        assert "HTTP 401" in bad.text
        assert "Credenciales inválidas" in bad.text
        assert "enviali_token" not in client.cookies

        client.post("/acciones/login", data={"email": "admin@enviali.local", "password": "admin123"})
        assert "enviali_token" in client.cookies

        out = client.post("/acciones/logout")
        assert out.status_code == 200
        assert out.headers.get("hx-redirect") == "/"
        assert "Sesión cerrada" in out.text
        assert "enviali_token" not in client.cookies


def test_cotizar_envio_volumetrico_y_sku_faltante() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        ok_resp = client.post(
            "/acciones/cotizar",
            data={
                "store_id": "tienda-1",
                "producto_sku": "IND-REM-001",
                "cantidad": "2",
                "zona_codigo": "2",
            },
        )
        assert ok_resp.status_code == 200
        assert "Cotización volumétrica" in ok_resp.text
        assert "$4812.5" in ok_resp.text

        missing = client.post(
            "/acciones/cotizar",
            data={
                "store_id": "tienda-1",
                "producto_sku": "NO-EXISTE",
                "cantidad": "1",
                "zona_codigo": "1",
            },
        )
        assert missing.status_code == 200
        assert "HTTP 404" in missing.text
        assert "SKU no encontrado" in missing.text


def test_avanzar_estado_y_entregar_otp() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        unauth = client.post(
            "/acciones/avanzar-estado",
            data={
                "tracking_code": "ENV-NOAUTH01",
                "nuevo_estado": "DESPACHADO_TIENDA",
                "version_esperada": "1",
                "actor_rol": "TIENDA",
            },
        )
        assert unauth.status_code == 200
        assert "HTTP 401" in unauth.text

        client.post("/acciones/login", data={"email": "chofer@enviali.local", "password": "chofer123"})

        short_otp = client.post(
            "/acciones/entregar",
            data={"tracking_code": "ENV-ROUTE002", "version_esperada": "3", "otp_pin": "12"},
        )
        assert short_otp.status_code == 200
        assert "HTTP 400" in short_otp.text
        assert "4 dígitos" in short_otp.text

        wrong_otp = client.post(
            "/acciones/entregar",
            data={"tracking_code": "ENV-ROUTE002", "version_esperada": "3", "otp_pin": "0000"},
        )
        assert wrong_otp.status_code == 200
        assert "HTTP 403" in wrong_otp.text
        assert "otp_invalido" in wrong_otp.text

        valid_otp = client.post(
            "/acciones/entregar",
            data={"tracking_code": "ENV-ROUTE002", "version_esperada": "3", "otp_pin": "1234"},
        )
        assert valid_otp.status_code == 200
        assert "ENTREGADO" in valid_otp.text
        assert valid_otp.headers.get("hx-trigger") == "enviali:envios-changed"


def test_partials_envios_detalle_y_chofer_entregas() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        pub_list = client.get("/partials/envios")
        assert pub_list.status_code == 200
        assert "Iniciá sesión" in pub_list.text

        pub_driver = client.get("/partials/chofer-entregas")
        assert pub_driver.status_code == 200
        assert "Iniciá sesión como Chofer" in pub_driver.text

        client.post("/acciones/login", data={"email": "tienda1@enviali.local", "password": "tienda123"})
        tienda_list = client.get("/partials/envios?q=ABC")
        assert tienda_list.status_code == 200
        assert "ENV-ABC12345" in tienda_list.text
        assert "ENV-ROUTE002" not in tienda_list.text

        detail = client.get("/partials/envio-detalle?tracking_code=ENV-ABC12345&store_id=tienda-1")
        assert detail.status_code == 200
        assert "Nodo Central (PostgreSQL)" in detail.text
        assert "Réplica tienda-1 (SQLite)" in detail.text

        client.post("/acciones/login", data={"email": "chofer@enviali.local", "password": "chofer123"})
        pickup = client.get("/partials/chofer-entregas?estado=DESPACHADO_TIENDA")
        assert pickup.status_code == 200
        assert "ENV-PICKUP01" in pickup.text
        assert "Confirmar ingreso en depósito" in pickup.text

        in_transit = client.get("/partials/chofer-entregas?estado=EN_TRANSITO")
        assert in_transit.status_code == 200
        assert "ENV-ROUTE002" in in_transit.text
        assert "data-otp-group" in in_transit.text


def test_failover_status_y_reconciliar_incluyendo_degradacion() -> None:
    app_mixed = create_app(http_client=_mock_client(central_up=True, tienda2_failover=True))
    with TestClient(app_mixed) as client:
        failover = client.get("/partials/failover?store_id=all")
        assert failover.status_code == 200
        assert "normal" in failover.text
        assert "failover_sqlite" in failover.text

        reconcile = client.post("/acciones/reconciliar", data={"store_id": "all"})
        assert reconcile.status_code == 200
        assert "reconciliada" in reconcile.text
        assert reconcile.headers.get("hx-trigger") == "enviali:failover-changed"

    app_down = create_app(http_client=_mock_client(central_up=False))
    with TestClient(app_down) as client_down:
        failover_down = client_down.get("/partials/failover?store_id=tienda-1")
        assert failover_down.status_code == 200
        assert "failover_sqlite" in failover_down.text

        rec_down = client_down.post("/acciones/reconciliar", data={"store_id": "tienda-1"})
        assert rec_down.status_code == 200
        assert "HTTP 503" in rec_down.text


def test_admin_crear_usuario_201_y_forbidden() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as client:
        client.post("/acciones/login", data={"email": "tienda1@enviali.local", "password": "tienda123"})
        forbidden = client.post(
            "/acciones/crear-usuario",
            data={
                "email": "nuevo@enviali.local",
                "nombre": "Nuevo Operador",
                "password": "password123",
                "rol": "CHOFER",
            },
        )
        assert forbidden.status_code == 200
        assert "HTTP 403" in forbidden.text

        client.post("/acciones/login", data={"email": "admin@enviali.local", "password": "admin123"})
        created = client.post(
            "/acciones/crear-usuario",
            data={
                "email": "nuevo@enviali.local",
                "nombre": "Nuevo Operador",
                "password": "password123",
                "rol": "CHOFER",
            },
        )
        assert created.status_code == 200
        assert "201 Created" in created.text
        assert "nuevo@enviali.local" in created.text


def _all_down_client() -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network unreachable", request=request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_degradacion_total_vercel_hobby_todos_los_nodos_caidos(monkeypatch) -> None:
    monkeypatch.delenv("GATEWAY_URL", raising=False)
    app = create_app(http_client=_all_down_client())
    with TestClient(app) as client:
        index = client.get("/")
        nodos = client.get("/partials/nodos")
        registry = client.get("/partials/registry")
        failover = client.get("/partials/failover?store_id=all")
        cache = client.get("/partials/cache")
        breaker = client.get("/partials/circuit-breaker?store_id=all")
        tracking = client.get("/partials/tracking?tracking_code=ENV-ABC12345&store_id=tienda-1")
        login = client.post("/acciones/login", data={"email": "admin@enviali.local", "password": "admin123"})
        css = client.get("/static/css/tokens.css")

    assert index.status_code == 200
    assert "Nodos operativos: 0 / 3" in index.text
    assert "Nodo Central fuera de línea" in index.text
    assert nodos.status_code == 200 and "Nodos operativos: 0 / 3" in nodos.text
    assert registry.status_code == 200 and "Degradado" in registry.text
    assert failover.status_code == 200 and "unavailable" in failover.text
    assert cache.status_code == 200 and "Degradado" in cache.text
    assert breaker.status_code == 200 and "No disponible" in breaker.text
    assert tracking.status_code == 200 and "DOWN / No disponible" in tracking.text
    assert login.status_code == 200 and "HTTP 503" in login.text
    assert css.status_code == 200


# ---------------------------------------------------------------------------
# Tests M6: Caché Redis, Circuit Breaker, Multi-réplica y Segregación UI
# ---------------------------------------------------------------------------


def test_partials_cache_metricas_y_degradacion_200(monkeypatch) -> None:
    monkeypatch.delenv("GATEWAY_URL", raising=False)
    app_ok = create_app(http_client=_mock_client(central_up=True, cache_enabled=True))
    with TestClient(app_ok) as client:
        resp = client.get("/partials/cache")
    assert resp.status_code == 200
    assert "Proxy de Caché Redis (Central)" in resp.text
    assert "Activa · TTL 60 s" in resp.text
    assert "75.0%" in resp.text
    assert "18 / 6" in resp.text
    assert "central-ctr" in resp.text

    monkeypatch.setenv("GATEWAY_URL", "http://gateway")
    app_gw = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app_gw) as client_gw:
        resp_gw = client_gw.get("/partials/cache")
    assert resp_gw.status_code == 200
    assert "http://gateway/api/v1/resiliencia/cache" in resp_gw.text
    assert "gw-central" in resp_gw.text

    app_404 = create_app(http_client=_mock_client(central_up=True, cache_404=True))
    with TestClient(app_404) as client_404:
        resp_404 = client_404.get("/partials/cache")
    assert resp_404.status_code == 200
    assert "Degradado" in resp_404.text
    assert "HTTP 404" in resp_404.text

    monkeypatch.delenv("GATEWAY_URL", raising=False)
    app_down = create_app(http_client=_mock_client(central_up=False))
    with TestClient(app_down) as client_down:
        resp_down = client_down.get("/partials/cache")
    assert resp_down.status_code == 200
    assert "Degradado" in resp_down.text


def test_partials_circuit_breaker_estados_y_degradacion_200(monkeypatch) -> None:
    monkeypatch.delenv("GATEWAY_URL", raising=False)
    app = create_app(
        http_client=_mock_client(central_up=True, cb_state_t1="closed", cb_state_t2="open")
    )
    with TestClient(app) as client:
        all_resp = client.get("/partials/circuit-breaker?store_id=all")
        assert all_resp.status_code == 200
        assert "Circuit Breaker · Tienda 1" in all_resp.text
        assert "CLOSED" in all_resp.text
        assert "Circuit Breaker · Tienda 2" in all_resp.text
        assert "OPEN" in all_resp.text

        single_resp = client.get("/partials/circuit-breaker?store_id=tienda-1")
        assert single_resp.status_code == 200
        assert "Tienda 1" in single_resp.text
        assert "Tienda 2" not in single_resp.text

    app_half = create_app(
        http_client=_mock_client(central_up=True, cb_state_t1="half_open", cb_state_t2="closed")
    )
    with TestClient(app_half) as client_half:
        half_resp = client_half.get("/partials/circuit-breaker?store_id=tienda-1")
        assert half_resp.status_code == 200
        assert "HALF-OPEN" in half_resp.text

    monkeypatch.setenv("GATEWAY_URL", "http://gateway")
    app_gw = create_app(http_client=_mock_client(central_up=True, cb_404=True))
    with TestClient(app_gw) as client_gw:
        resp_404 = client_gw.get("/partials/circuit-breaker?store_id=all")
    assert resp_404.status_code == 200
    assert "HTTP 404" in resp_404.text
    assert "Endpoint M6 pendiente en backend" in resp_404.text


def test_partials_registry_multi_replica_central_escalado(monkeypatch) -> None:
    monkeypatch.setenv("GATEWAY_URL", "http://gateway")
    app = create_app(http_client=_mock_client(central_up=True, central_replicas=3))
    with TestClient(app) as client:
        resp = client.get("/partials/registry")
    assert resp.status_code == 200
    assert "Central escalado · 3 réplicas activas" in resp.text
    assert "central-r1" in resp.text
    assert "central-r2" in resp.text
    assert "central-r3" in resp.text


def test_segregacion_ui_m6_por_rol_y_failover_resumen() -> None:
    app = create_app(http_client=_mock_client(central_up=True, cb_state_t1="closed"))

    with TestClient(app) as pub:
        r_pub = pub.get("/")
        assert 'id="admin-cb-slot"' not in r_pub.text
        assert 'id="admin-cache-slot"' not in r_pub.text
        assert 'id="store-cb-slot"' not in r_pub.text

    with TestClient(app) as chofer:
        chofer.post("/acciones/login", data={"email": "chofer@enviali.local", "password": "chofer123"})
        r_chofer = chofer.get("/")
        assert 'id="admin-cb-slot"' not in r_chofer.text
        assert 'id="store-cb-slot"' not in r_chofer.text

    with TestClient(app) as tienda:
        tienda.post("/acciones/login", data={"email": "tienda1@enviali.local", "password": "tienda123"})
        r_tienda = tienda.get("/")
        assert 'id="store-cb-slot"' in r_tienda.text
        assert "/partials/circuit-breaker?store_id=tienda-1" in r_tienda.text
        assert 'id="admin-cache-slot"' not in r_tienda.text

        failover = tienda.get("/partials/failover?store_id=tienda-1")
        assert failover.status_code == 200
        assert "Circuit Breaker" in failover.text
        assert "CLOSED (0/3)" in failover.text

    with TestClient(app) as admin:
        admin.post("/acciones/login", data={"email": "admin@enviali.local", "password": "admin123"})
        r_admin = admin.get("/")
        assert 'id="admin-cb-slot"' in r_admin.text
        assert 'id="admin-cache-slot"' in r_admin.text
        assert "/partials/circuit-breaker?store_id=all" in r_admin.text
        assert "/partials/cache" in r_admin.text


def test_mapa_privacidad_public_vs_exacto_tienda_admin() -> None:
    app = create_app(http_client=_mock_client(central_up=True))

    with TestClient(app) as pub:
        r_pub = pub.get("/partials/tracking?tracking_code=ENV-ABC12345&store_id=tienda-1")
        assert r_pub.status_code == 200
        pub_html = html.unescape(r_pub.text)
        assert "data-enviali-map" in pub_html
        assert '"mode": "approx"' in pub_html
        assert '"origin_approx"' in pub_html
        assert '"destination_approx"' in pub_html
        assert '"checkpoints"' in pub_html
        assert "Ubicación aproximada por checkpoints · Privacidad activa" in pub_html
        assert '"corridor"' not in pub_html
        assert "exact_destination" not in pub_html
        assert '"destination"' not in pub_html

    with TestClient(app) as tienda:
        tienda.post("/acciones/login", data={"email": "tienda1@enviali.local", "password": "tienda123"})
        r_tienda = tienda.get("/partials/envio-detalle?tracking_code=ENV-ABC12345&store_id=tienda-1")
        assert r_tienda.status_code == 200
        tienda_html = html.unescape(r_tienda.text)
        assert "data-enviali-map" in tienda_html
        assert '"mode": "exact"' in tienda_html
        assert '"origin"' in tienda_html
        assert '"depot"' in tienda_html
        assert '"destination"' in tienda_html

    with TestClient(app) as admin:
        admin.post("/acciones/login", data={"email": "admin@enviali.local", "password": "admin123"})
        r_admin = admin.get("/partials/envio-detalle?tracking_code=ENV-ABC12345&store_id=tienda-1")
        assert r_admin.status_code == 200
        assert '"mode": "exact"' in html.unescape(r_admin.text)


def test_mapa_ruta_chofer_en_entregas() -> None:
    app = create_app(http_client=_mock_client(central_up=True))
    with TestClient(app) as chofer:
        chofer.post("/acciones/login", data={"email": "chofer@enviali.local", "password": "chofer123"})
        resp = chofer.get("/partials/chofer-entregas?estado=EN_TRANSITO")
        assert resp.status_code == 200
        body = html.unescape(resp.text)
        assert "data-enviali-map" in body
        assert '"mode": "driver"' in body
        assert "ENV-ROUTE002" in body
        assert 'data-driver-focus="ENV-ROUTE002"' in body


def test_static_enviali_map_js_y_resiliencia_ui(monkeypatch) -> None:
    monkeypatch.delenv("GATEWAY_URL", raising=False)
    app = create_app(http_client=_mock_client(central_up=True))

    with TestClient(app) as pub:
        assert pub.get("/static/js/enviali-map.js").status_code == 200
        assert 'id="infra-autopoll-toggle"' not in pub.get("/").text
        assert "table-scroll" in pub.get("/partials/nodos").text
        assert "table-scroll" in pub.get("/partials/registry").text

    with TestClient(app) as tienda:
        tienda.post("/acciones/login", data={"email": "tienda1@enviali.local", "password": "tienda123"})
        assert 'id="infra-autopoll-toggle"' not in tienda.get("/").text

    with TestClient(app) as chofer:
        chofer.post("/acciones/login", data={"email": "chofer@enviali.local", "password": "chofer123"})
        assert 'id="infra-autopoll-toggle"' not in chofer.get("/").text

    with TestClient(app) as admin:
        admin.post("/acciones/login", data={"email": "admin@enviali.local", "password": "admin123"})
        assert 'id="infra-autopoll-toggle"' in admin.get("/").text

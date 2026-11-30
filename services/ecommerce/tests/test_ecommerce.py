"""Tests de aislamiento, checkout REST y replicación Pub/Sub para e-commerce."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import Producto, apply_tracking_event, create_app


def test_isolated_sqlite_per_store_and_idempotent_seed(tmp_path: Path) -> None:
    """Verifica bases SQLite separadas por rubro e idempotencia del seed entre reinicios."""
    t1_db = tmp_path / "t1.db"
    t2_db = tmp_path / "t2.db"

    app_t1 = create_app("tienda-1", "Tienda 1 - Indumentaria", "indumentaria", str(t1_db))
    app_t2 = create_app("tienda-2", "Tienda 2 - Alimentos", "alimentos", str(t2_db))

    with TestClient(app_t1) as client_t1, TestClient(app_t2) as client_t2:
        r1 = client_t1.get("/health")
        r2 = client_t2.get("/health")
        assert r1.status_code == 200
        assert r2.status_code == 200

        d1 = r1.json()
        d2 = r2.json()
        assert d1["status"] == "ok" and d1["db_engine"] == "sqlite"
        assert d2["status"] == "ok" and d2["db_engine"] == "sqlite"
        assert d1["store_id"] == "tienda-1" and d1["rubro"] == "indumentaria"
        assert d2["store_id"] == "tienda-2" and d2["rubro"] == "alimentos"
        assert d1["db_path"] != d2["db_path"]
        assert d1["productos_count"] == 2
        assert d2["productos_count"] == 2

        with Session(app_t1.state.engine) as s1, Session(app_t2.state.engine) as s2:
            skus_t1 = set(s1.scalars(select(Producto.sku)))
            skus_t2 = set(s2.scalars(select(Producto.sku)))
            assert skus_t1 == {"IND-REM-001", "IND-CAM-002"}
            assert skus_t2 == {"ALI-YER-001", "ALI-CAF-002"}

    # Segundo arranque sobre la misma BD de tienda-1 debe mantener exactamente 2 productos.
    with TestClient(create_app("tienda-1", "Tienda 1 - Indumentaria", "indumentaria", str(t1_db))) as client_t1:
        r_again = client_t1.get("/health")
        assert r_again.status_code == 200
        assert r_again.json()["productos_count"] == 2


def test_info_endpoint(tmp_path: Path) -> None:
    """Verifica que /info devuelva metadata correcta del nodo e-commerce."""
    t2_db = tmp_path / "t2_info.db"
    application = create_app("tienda-2", "Tienda 2 - Alimentos", "alimentos", str(t2_db))

    with TestClient(application) as client:
        resp = client.get("/info")
        assert resp.status_code == 200
        data = resp.json()
        assert data["store_id"] == "tienda-2"
        assert data["rubro"] == "alimentos"
        assert data["execution_model"] == "microservicios"
        assert data["network"] == "enviali-net"
        assert data["db_engine"] == "sqlite"


def test_health_returns_503_when_db_fails(tmp_path: Path) -> None:
    """Verifica que /health responda 503 si falla la consulta al SQLite local."""
    db_file = tmp_path / "fail.db"
    application = create_app("tienda-1", "Tienda 1 - Indumentaria", "indumentaria", str(db_file))

    with TestClient(application) as client:
        with application.state.engine.begin() as conn:
            conn.execute(text("DROP TABLE productos"))

        resp = client.get("/health")
        assert resp.status_code == 503
        assert resp.json()["detail"] == "database unavailable"


def test_checkout_sincrono_persiste_orden_y_replica_y_falla_503_si_cae_central(tmp_path: Path) -> None:
    """Verifica POST /checkout autenticado contra Central mockeado y respuesta 503 ante caída."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(
                200,
                json={"access_token": "tok-tienda-1", "token_type": "bearer", "expires_in": 3600},
            )
        if request.url.path == "/api/v1/cotizar":
            return httpx.Response(200, json={"zona_codigo": 2, "costo_total": 4812.5, "peso_facturable_kg": 0.35})
        if request.url.path == "/api/v1/envios":
            if request.headers.get("authorization") != "Bearer tok-tienda-1":
                return httpx.Response(401, json={"detail": "missing bearer"})
            return httpx.Response(
                201,
                json={
                    "tracking_code": "ENV-TEST0001",
                    "otp_pin": "4321",
                    "estado": "CREADO",
                    "version": 1,
                    "costo_total": 4812.5,
                    "ultima_ubicacion": "Depósito Tienda 1 - Indumentaria",
                },
            )
        return httpx.Response(404)

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "t1_checkout.db"),
        central_api_url="http://central:8000",
        http_client=mock_client,
        enable_pubsub_worker=False,
        enable_registry_heartbeat=False,
        enable_startup_reconcile=False,
    )

    with TestClient(app) as client:
        prods = client.get("/productos")
        assert prods.status_code == 200
        assert len(prods.json()) == 2

        chk = client.post(
            "/checkout",
            json={
                "producto_sku": "IND-REM-001",
                "cantidad": 1,
                "zona_codigo": 2,
                "comprador_email": "ana@example.com",
                "direccion_destino": "Av. Colón 500, Córdoba",
            },
        )
        assert chk.status_code == 201
        body = chk.json()
        assert body["tracking_code"] == "ENV-TEST0001"
        assert body["costo_envio"] == 4812.5
        assert body["version"] == 1

        rep = client.get("/replica/tracking/ENV-TEST0001")
        assert rep.status_code == 200
        assert rep.json()["source"] == "sqlite_replica"
        assert rep.json()["estado_actual"] == "CREADO"
        assert rep.json()["version_central"] == 1

    # Ahora simulando Central caído: checkout debe responder 503 sin tocar stock ni órdenes.
    down_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError("down", request=req)))
    )
    app_down = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "t1_down.db"),
        central_api_url="http://central:8000",
        http_client=down_client,
        enable_pubsub_worker=False,
    )
    with TestClient(app_down) as client_down:
        fail = client_down.post(
            "/checkout",
            json={
                "producto_sku": "IND-REM-001",
                "cantidad": 1,
                "zona_codigo": 1,
                "comprador_email": "ana@example.com",
                "direccion_destino": "Av. Colón 500",
            },
        )
        assert fail.status_code == 503
        assert len(client_down.get("/ordenes").json()) == 0


def test_apply_tracking_event_idempotencia_y_orden_causal(tmp_path: Path) -> None:
    """Verifica filtrado por tienda, descarte de duplicados/obsoletos y avance monotónico."""
    app = create_app(
        "tienda-1",
        "Tienda 1 - Indumentaria",
        "indumentaria",
        str(tmp_path / "t1_pubsub.db"),
        enable_pubsub_worker=False,
    )

    with TestClient(app) as client:
        sf = app.state.session_factory

        # Evento de otra tienda: se ignora.
        assert not apply_tracking_event(
            sf,
            "tienda-1",
            {"event_id": "e0", "tienda_id": "tienda-2", "tracking_code": "ENV-OTRA", "estado": "CREADO", "version": 1},
        )

        # Llega versión 1 y luego versión 2.
        assert apply_tracking_event(
            sf,
            "tienda-1",
            {
                "event_id": "e1",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-SYNC01",
                "estado": "CREADO",
                "version": 1,
                "ultima_ubicacion": "Origen",
            },
        )
        assert apply_tracking_event(
            sf,
            "tienda-1",
            {
                "event_id": "e2",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-SYNC01",
                "estado": "DESPACHADO_TIENDA",
                "version": 2,
                "ultima_ubicacion": "Despacho Tienda 1",
            },
        )

        # Duplicado de versión 2 o atrasado versión 1: descartados idempotentemente.
        assert not apply_tracking_event(
            sf,
            "tienda-1",
            {
                "event_id": "e2-dup",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-SYNC01",
                "estado": "DESPACHADO_TIENDA",
                "version": 2,
            },
        )
        assert not apply_tracking_event(
            sf,
            "tienda-1",
            {
                "event_id": "e1-old",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-SYNC01",
                "estado": "CREADO",
                "version": 1,
            },
        )

        # Llega versión 3: avanza correctamente.
        assert apply_tracking_event(
            sf,
            "tienda-1",
            {
                "event_id": "e3",
                "tienda_id": "tienda-1",
                "tracking_code": "ENV-SYNC01",
                "estado": "EN_TRANSITO",
                "version": 3,
                "ultima_ubicacion": "En Camino Córdoba",
            },
        )

        rep = client.get("/replica/tracking/ENV-SYNC01")
        assert rep.status_code == 200
        data = rep.json()
        assert data["estado_actual"] == "EN_TRANSITO"
        assert data["version_central"] == 3
        assert data["ultimo_event_id"] == "e3"

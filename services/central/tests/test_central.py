"""Tests de verificación y comunicación síncrona/asíncrona para el Nodo Central."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


def test_health_and_seed_idempotency(tmp_path: Path) -> None:
    """Verifica /health y que el seed de tarifas_zona sea idempotente entre reinicios."""
    db_url = f"sqlite:///{tmp_path / 'central.db'}"

    with TestClient(create_app(db_url)) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["service"] == "central"
        assert data["db_engine"] == "sqlite"
        assert data["tarifas_count"] == 3
        assert isinstance(data["hostname"], str) and data["hostname"]

    with TestClient(create_app(db_url)) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["tarifas_count"] == 3


def test_info_endpoint(tmp_path: Path) -> None:
    """Verifica que /info reporte modelo microservicios y red enviali-net."""
    db_url = f"sqlite:///{tmp_path / 'central_info.db'}"

    with TestClient(create_app(db_url)) as client:
        resp = client.get("/info")
        assert resp.status_code == 200
        data = resp.json()
        assert data["service"] == "central"
        assert data["execution_model"] == "microservicios"
        assert data["network"] == "enviali-net"
        assert data["db_engine"] == "sqlite"


def test_health_returns_503_when_db_fails(tmp_path: Path) -> None:
    """Verifica que /health responda 503 si falla la consulta a la base de datos."""
    db_url = f"sqlite:///{tmp_path / 'central_fail.db'}"
    application = create_app(db_url)

    with TestClient(application) as client:
        with application.state.engine.begin() as conn:
            conn.execute(text("DROP TABLE tarifas_zona"))

        resp = client.get("/health")
        assert resp.status_code == 503
        assert resp.json()["detail"] == "database unavailable"


def test_cotizacion_volumetrica_y_peso_real(tmp_path: Path) -> None:
    """Verifica cálculo tomando el mayor entre peso real y volumétrico por zona."""
    db_url = f"sqlite:///{tmp_path / 'central_cot.db'}"
    with TestClient(create_app(db_url)) as client:
        # Caja voluminosa y liviana: (50*40*30)/5000 = 12.0 kg > 1.5 kg real, Zona 2 (mult 1.25)
        resp_vol = client.post(
            "/api/v1/cotizar",
            json={"largo_cm": 50, "ancho_cm": 40, "alto_cm": 30, "peso_real_kg": 1.5, "zona_codigo": 2},
        )
        assert resp_vol.status_code == 200
        vol = resp_vol.json()
        assert vol["peso_volumetrico_kg"] == 12.0
        assert vol["peso_facturable_kg"] == 12.0
        # (3500 + 12 * 1000) * 1.25 = 19375.0
        assert vol["costo_total"] == 19375.0

        # Paquete chico y pesado: (20*10*10)/5000 = 0.4 kg < 4.0 kg real, Zona 1 (mult 1.0)
        resp_real = client.post(
            "/api/v1/cotizar",
            json={"largo_cm": 20, "ancho_cm": 10, "alto_cm": 10, "peso_real_kg": 4.0, "zona_codigo": 1},
        )
        assert resp_real.status_code == 200
        real = resp_real.json()
        assert real["peso_facturable_kg"] == 4.0
        assert real["costo_total"] == 5700.0


def test_crear_envio_publica_evento_y_transiciona(tmp_path: Path) -> None:
    """Verifica alta de envío autenticada, captura Pub/Sub y bitácora de historial."""
    db_url = f"sqlite:///{tmp_path / 'central_envios.db'}"
    eventos_publicados: list[dict[str, object]] = []

    def fake_publisher(event: dict[str, object]) -> bool:
        eventos_publicados.append(event)
        return True

    with TestClient(create_app(db_url, publisher=fake_publisher, enable_registry_heartbeat=False)) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "tienda1@enviali.local", "password": "tienda123"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        creado = client.post(
            "/api/v1/envios",
            headers=headers,
            json={
                "tienda_id": "tienda-1",
                "orden_externa_id": "ORD-100",
                "zona_codigo": 1,
                "largo_cm": 30,
                "ancho_cm": 25,
                "alto_cm": 10,
                "peso_real_kg": 1.2,
            },
        )
        assert creado.status_code == 201
        data = creado.json()
        code = data["tracking_code"]
        assert code.startswith("ENV-")
        assert data["version"] == 1
        assert len(data["otp_pin"]) == 4
        assert data["evento_publicado"] is True
        assert len(eventos_publicados) == 1
        assert eventos_publicados[0]["estado"] == "CREADO"

        upd = client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=headers,
            json={"nuevo_estado": "DESPACHADO_TIENDA", "version_esperada": 1},
        )
        assert upd.status_code == 200
        assert upd.json()["version"] == 2
        assert len(eventos_publicados) == 2
        assert eventos_publicados[1]["version"] == 2

        detalle = client.get(f"/api/v1/envios/{code}")
        assert detalle.status_code == 200
        assert len(detalle.json()["historial"]) == 2
        assert detalle.json()["historial"][1]["actor_rol"] == "TIENDA"

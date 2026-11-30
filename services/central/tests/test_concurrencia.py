"""Prueba de concurrencia optimista (HTTP 409 Conflict) autenticada con JWT en Central."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import threading

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


def _login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_doble_actualizacion_concurrente_resuelta_con_409(tmp_path: Path) -> None:
    """Dos escrituras autorizadas simultáneas con version_esperada=1: una gana (200) y otra recibe 409."""
    db_url = f"sqlite:///{tmp_path / 'concurrencia.db'}"
    eventos: list[dict[str, object]] = []
    app = create_app(db_url, publisher=lambda ev: eventos.append(ev) or True, enable_registry_heartbeat=False)

    with TestClient(app) as setup_client:
        headers_t1 = _login_headers(setup_client, "tienda1@enviali.local", "tienda123")
        headers_admin = _login_headers(setup_client, "admin@enviali.local", "admin123")

        creado = setup_client.post(
            "/api/v1/envios",
            headers=headers_t1,
            json={
                "tienda_id": "tienda-1",
                "orden_externa_id": "ORD-CONC-1",
                "zona_codigo": 2,
                "largo_cm": 30,
                "ancho_cm": 20,
                "alto_cm": 10,
                "peso_real_kg": 1.0,
            },
        )
        assert creado.status_code == 201
        tracking_code = creado.json()["tracking_code"]

        barrera = threading.Barrier(2)

        def disparar_actualizacion(actor: str, auth_headers: dict[str, str]) -> tuple[int, dict[str, object]]:
            # Cada hilo usa un TestClient propio sin re-disparar el lifespan sobre la app compartida.
            local_client = TestClient(app)
            barrera.wait(timeout=5)
            resp = local_client.patch(
                f"/api/v1/envios/{tracking_code}/estado",
                headers=auth_headers,
                json={
                    "nuevo_estado": "DESPACHADO_TIENDA",
                    "version_esperada": 1,
                    "ultima_ubicacion": f"Depósito ({actor})",
                },
            )
            return resp.status_code, resp.json()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(disparar_actualizacion, "TIENDA", headers_t1)
            f2 = pool.submit(disparar_actualizacion, "ADMIN", headers_admin)
            resultados = [f1.result(timeout=10), f2.result(timeout=10)]

        codigos = sorted(status for status, _ in resultados)
        assert codigos == [200, 409]

        ganador = next(body for status, body in resultados if status == 200)
        conflicto = next(body for status, body in resultados if status == 409)
        assert ganador["version"] == 2
        assert ganador["estado"] == "DESPACHADO_TIENDA"
        assert conflicto["detail"]["error"] == "version_conflict"
        assert conflicto["detail"]["version_esperada"] == 1
        assert conflicto["detail"]["version_actual"] == 2

        estado_final = setup_client.get(f"/api/v1/envios/{tracking_code}")
        assert estado_final.status_code == 200
        body_final = estado_final.json()
        assert body_final["version"] == 2
        assert len(body_final["historial"]) == 2


def test_reintento_tras_releer_version_actualizada(tmp_path: Path) -> None:
    """Tras un 409, re-leer version=2 y reintentar con version_esperada=2 como CHOFER tiene éxito."""
    db_url = f"sqlite:///{tmp_path / 'reintento.db'}"
    app = create_app(db_url, publisher=lambda _ev: True, enable_registry_heartbeat=False)

    with TestClient(app) as client:
        headers_t2 = _login_headers(client, "tienda2@enviali.local", "tienda234")
        headers_chofer = _login_headers(client, "chofer@enviali.local", "chofer123")

        tracking_code = client.post(
            "/api/v1/envios",
            headers=headers_t2,
            json={
                "tienda_id": "tienda-2",
                "orden_externa_id": "ORD-RETRY-1",
                "zona_codigo": 1,
                "largo_cm": 20,
                "ancho_cm": 15,
                "alto_cm": 10,
                "peso_real_kg": 0.8,
            },
        ).json()["tracking_code"]

        ok1 = client.patch(
            f"/api/v1/envios/{tracking_code}/estado",
            headers=headers_t2,
            json={"nuevo_estado": "DESPACHADO_TIENDA", "version_esperada": 1},
        )
        assert ok1.status_code == 200

        colision = client.patch(
            f"/api/v1/envios/{tracking_code}/estado",
            headers=headers_chofer,
            json={"nuevo_estado": "EN_TRANSITO", "version_esperada": 1},
        )
        assert colision.status_code == 409
        version_actual = colision.json()["detail"]["version_actual"]
        assert version_actual == 2

        reintento = client.patch(
            f"/api/v1/envios/{tracking_code}/estado",
            headers=headers_chofer,
            json={"nuevo_estado": "EN_TRANSITO", "version_esperada": version_actual},
        )
        assert reintento.status_code == 200
        assert reintento.json()["version"] == 3
        assert reintento.json()["estado"] == "EN_TRANSITO"

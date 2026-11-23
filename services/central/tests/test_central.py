"""Tests mínimos de verificación para el Nodo Central."""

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

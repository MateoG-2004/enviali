"""Tests mínimos de aislamiento y operación para el servicio e-commerce."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import Producto, create_app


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

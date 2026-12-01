"""Tests del Proxy de Caché en Redis, invalidación y degradación limpia en Central (M6)."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
from redis.exceptions import RedisError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


class FakeCacheRedis:
    """Stub síncrono de Redis en memoria para probar hits, misses, TTL e invalidación."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    def get(self, key: str) -> str | None:
        if self.fail:
            raise RedisError("redis cache unavailable")
        return self.store.get(key)

    def setex(self, key: str, ttl: int, value: str) -> bool:
        if self.fail:
            raise RedisError("redis cache unavailable")
        self.store[key] = value
        self.ttls[key] = ttl
        return True

    def delete(self, key: str) -> int:
        if self.fail:
            raise RedisError("redis cache unavailable")
        existed = 1 if key in self.store else 0
        self.store.pop(key, None)
        return existed

    def incr(self, key: str) -> int:
        if self.fail:
            raise RedisError("redis cache unavailable")
        new_val = int(self.store.get(key, "0")) + 1
        self.store[key] = str(new_val)
        return new_val

    def mget(self, *keys: str) -> list[str | None]:
        if self.fail:
            raise RedisError("redis cache unavailable")
        return [self.store.get(k) for k in keys]


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_cotizar_usa_proxy_de_cache_redis(tmp_path: Path) -> None:
    """Verifica miss inicial, cache hit posterior y métricas en GET /api/v1/resiliencia/cache."""
    fake_cache = FakeCacheRedis()
    app = create_app(
        f"sqlite:///{tmp_path / 'cache_cotizar.db'}",
        enable_registry_heartbeat=False,
        cache_client=fake_cache,
        cache_ttl_seconds=45,
    )
    payload = {"largo_cm": 30, "ancho_cm": 20, "alto_cm": 15, "peso_real_kg": 1.2, "zona_codigo": 1}

    with TestClient(app) as client:
        r1 = client.post("/api/v1/cotizar", json=payload)
        assert r1.status_code == 200
        r2 = client.post("/api/v1/cotizar", json=payload)
        assert r2.status_code == 200
        assert r1.json() == r2.json()

        stats = client.get("/api/v1/resiliencia/cache")
        assert stats.status_code == 200
        body = stats.json()
        assert body["enabled"] is True
        assert body["ttl_seconds"] == 45
        assert body["misses"] == 1
        assert body["hits"] == 1
        assert body["hit_ratio"] == 0.5
        assert body["invalidations"] == 0
        assert isinstance(body["instance_id"], str) and len(body["instance_id"]) > 0


def test_tracking_cache_hit_e_invalidacion_en_cambio_estado(tmp_path: Path) -> None:
    """Cachea GET /envios/{code} e invalida la clave cuando muta el estado."""
    fake_cache = FakeCacheRedis()
    app = create_app(
        f"sqlite:///{tmp_path / 'cache_tracking.db'}",
        publisher=lambda _ev: True,
        enable_registry_heartbeat=False,
        cache_client=fake_cache,
    )

    with TestClient(app) as client:
        headers = _login(client, "tienda1@enviali.local", "tienda123")
        created = client.post(
            "/api/v1/envios",
            headers=headers,
            json={
                "tienda_id": "tienda-1",
                "orden_externa_id": "ORD-CACHE-1",
                "zona_codigo": 1,
                "largo_cm": 20,
                "ancho_cm": 15,
                "alto_cm": 10,
                "peso_real_kg": 1.0,
            },
        )
        assert created.status_code == 201
        code = created.json()["tracking_code"]

        g1 = client.get(f"/api/v1/envios/{code}")
        g2 = client.get(f"/api/v1/envios/{code}")
        assert g1.status_code == 200 and g2.status_code == 200
        assert g1.json()["estado"] == "CREADO"

        patch = client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=headers,
            json={"nuevo_estado": "DESPACHADO_TIENDA", "version_esperada": 1},
        )
        assert patch.status_code == 200

        g3 = client.get(f"/api/v1/envios/{code}")
        assert g3.status_code == 200
        assert g3.json()["estado"] == "DESPACHADO_TIENDA"
        assert g3.json()["version"] == 2

        stats = client.get("/api/v1/resiliencia/cache").json()
        assert stats["misses"] == 2
        assert stats["hits"] == 1
        assert stats["invalidations"] == 1


def test_cache_degrada_limpiamente_si_redis_falla(tmp_path: Path) -> None:
    """Si Redis cae, los endpoints operan directo contra BD y /resiliencia/cache informa enabled=False."""
    app = create_app(
        f"sqlite:///{tmp_path / 'cache_fail.db'}",
        enable_registry_heartbeat=False,
        cache_client=FakeCacheRedis(fail=True),
    )

    with TestClient(app) as client:
        cot = client.post(
            "/api/v1/cotizar",
            json={"largo_cm": 20, "ancho_cm": 20, "alto_cm": 10, "peso_real_kg": 1.0, "zona_codigo": 2},
        )
        assert cot.status_code == 200
        stats = client.get("/api/v1/resiliencia/cache")
        assert stats.status_code == 200
        assert stats.json()["enabled"] is False
        assert stats.json()["hits"] == 0
        assert stats.json()["misses"] == 0

"""Suite reproducible de pruebas de carga con Locust para Enviali (Módulo 6)."""

import os
from pathlib import Path
import random
import uuid

from locust import HttpUser, between, task

COTIZACION_PAYLOADS: tuple[dict[str, object], ...] = (
    {"largo_cm": 30, "ancho_cm": 25, "alto_cm": 10, "peso_real_kg": 1.2, "zona_codigo": 1},
    {"largo_cm": 45, "ancho_cm": 35, "alto_cm": 12, "peso_real_kg": 2.4, "zona_codigo": 2},
    {"largo_cm": 22, "ancho_cm": 14, "alto_cm": 9, "peso_real_kg": 1.05, "zona_codigo": 3},
)


def _resolve_ca_verify() -> str | bool:
    """Resuelve la ruta PEM de la CA interna sin desactivar verificación TLS."""
    for env_var in ("REQUESTS_CA_BUNDLE", "TLS_CA_CERT", "SSL_CERT_FILE"):
        candidate = os.getenv(env_var, "").strip()
        if candidate and Path(candidate).is_file():
            return candidate
    return True


class EnvialiApiUser(HttpUser):
    """Simula tráfico mixto (lecturas cacheadas en Redis y operaciones PostgreSQL autenticadas)."""

    wait_time = between(0.1, 0.4)
    tracking_pool: list[str] = []

    def on_start(self) -> None:
        self.client.verify = _resolve_ca_verify()
        self.headers: dict[str, str] = {}
        self.own_tracking: str | None = None

        email = os.getenv("LOADTEST_EMAIL", "tienda1@enviali.local")
        password = os.getenv("LOADTEST_PASSWORD", "tienda123")
        login_resp = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
            name="/api/v1/auth/login",
        )
        if login_resp.status_code == 200:
            token = login_resp.json().get("access_token", "")
            if token:
                self.headers = {"Authorization": f"Bearer {token}"}
                created = self._crear_envio(name="/api/v1/envios [seed]")
                if created:
                    self.own_tracking = created

    def _crear_envio(self, name: str = "/api/v1/envios") -> str | None:
        if not self.headers:
            return None
        resp = self.client.post(
            "/api/v1/envios",
            headers=self.headers,
            name=name,
            json={
                "tienda_id": "tienda-1",
                "orden_externa_id": f"LOCUST-{uuid.uuid4().hex[:8].upper()}",
                "zona_codigo": random.choice((1, 2, 3)),
                "largo_cm": 30,
                "ancho_cm": 20,
                "alto_cm": 12,
                "peso_real_kg": 1.5,
                "ultima_ubicacion": "Depósito Tienda 1 - Indumentaria",
            },
        )
        if resp.status_code == 201:
            code = resp.json().get("tracking_code")
            if isinstance(code, str) and code:
                if len(self.__class__.tracking_pool) < 50:
                    self.__class__.tracking_pool.append(code)
                return code
        return None

    @task(5)
    def cotizar_repetido(self) -> None:
        """Lectura/cálculo determinístico cacheado en Redis (`POST /api/v1/cotizar`)."""
        self.client.post(
            "/api/v1/cotizar",
            json=random.choice(COTIZACION_PAYLOADS),
            name="/api/v1/cotizar",
        )

    @task(4)
    def consultar_tracking(self) -> None:
        """Lectura repetida de tracking público cacheada en Redis (`GET /api/v1/envios/{code}`)."""
        pool = self.__class__.tracking_pool
        code = random.choice(pool[:10]) if pool else self.own_tracking
        if not code:
            return
        self.client.get(
            f"/api/v1/envios/{code}",
            name="/api/v1/envios/[tracking_code]",
        )

    @task(2)
    def consultar_registry(self) -> None:
        """Consulta de instancias activas en Service Registry Redis."""
        self.client.get("/api/v1/registry", name="/api/v1/registry")

    @task(1)
    def listar_envios_auth(self) -> None:
        """Listado autenticado directo a PostgreSQL sin caché."""
        if not self.headers:
            return
        self.client.get("/api/v1/envios", headers=self.headers, name="/api/v1/envios")

    @task(1)
    def crear_envio_auth(self) -> None:
        """Escritura transaccional en PostgreSQL + publicación Redis Pub/Sub."""
        self._crear_envio(name="/api/v1/envios")

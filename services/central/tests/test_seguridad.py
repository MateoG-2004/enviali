"""Tests de autenticación JWT, autorización RBAC, aislamiento multi-tenant y OTP/PIN (M5)."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import jwt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import JWT_ALGORITHM, create_app

TEST_SECRET = "enviali-test-jwt-secret-key-at-least-32-bytes"


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    return str(body["access_token"])


def test_login_seed_users_and_invalid_tokens(tmp_path: Path) -> None:
    """Verifica login bcrypt para los 4 roles, /auth/me y rechazo 401 ante tokens inválidos."""
    app = create_app(
        f"sqlite:///{tmp_path / 'seg_auth.db'}",
        enable_registry_heartbeat=False,
        jwt_secret=TEST_SECRET,
    )
    with TestClient(app) as client:
        for email, pw, expected_rol, expected_tienda in (
            ("admin@enviali.local", "admin123", "ADMIN", None),
            ("tienda1@enviali.local", "tienda123", "TIENDA", "tienda-1"),
            ("tienda2@enviali.local", "tienda234", "TIENDA", "tienda-2"),
            ("chofer@enviali.local", "chofer123", "CHOFER", None),
        ):
            token = _login(client, email, pw)
            me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert me.status_code == 200
            me_json = me.json()
            assert me_json["email"] == email
            assert me_json["rol"] == expected_rol
            assert me_json["tienda_id"] == expected_tienda
            assert "password_hash" not in me_json

        assert client.post("/api/v1/auth/login", json={"email": "tienda1@enviali.local", "password": "wrong"}).status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": "nadie@enviali.local", "password": "tienda123"}).status_code == 401

        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer no-es-jwt"}).status_code == 401

        forged = jwt.encode(
            {
                "sub": "admin@enviali.local",
                "rol": "ADMIN",
                "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
            },
            "otra-clave-secreta-distinta-32-bytes-min",
            algorithm=JWT_ALGORITHM,
        )
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401

        expired = jwt.encode(
            {
                "sub": "admin@enviali.local",
                "rol": "ADMIN",
                "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
            },
            TEST_SECRET,
            algorithm=JWT_ALGORITHM,
        )
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_crear_usuario_restringido_a_admin(tmp_path: Path) -> None:
    """Solo ADMIN crea cuentas operativas; TIENDA/CHOFER reciben 403 y duplicados 409."""
    app = create_app(
        f"sqlite:///{tmp_path / 'seg_users.db'}",
        enable_registry_heartbeat=False,
        jwt_secret=TEST_SECRET,
    )
    with TestClient(app) as client:
        tok_admin = _login(client, "admin@enviali.local", "admin123")
        tok_t1 = _login(client, "tienda1@enviali.local", "tienda123")
        tok_chofer = _login(client, "chofer@enviali.local", "chofer123")

        payload = {
            "email": "chofer2@enviali.local",
            "nombre": "Segundo Chofer",
            "password": "clave_segura_2",
            "rol": "CHOFER",
        }
        assert client.post("/api/v1/auth/usuarios", headers={"Authorization": f"Bearer {tok_t1}"}, json=payload).status_code == 403
        assert client.post("/api/v1/auth/usuarios", headers={"Authorization": f"Bearer {tok_chofer}"}, json=payload).status_code == 403

        creado = client.post("/api/v1/auth/usuarios", headers={"Authorization": f"Bearer {tok_admin}"}, json=payload)
        assert creado.status_code == 201
        assert creado.json()["rol"] == "CHOFER"

        duplicado = client.post("/api/v1/auth/usuarios", headers={"Authorization": f"Bearer {tok_admin}"}, json=payload)
        assert duplicado.status_code == 409

        sin_tienda = client.post(
            "/api/v1/auth/usuarios",
            headers={"Authorization": f"Bearer {tok_admin}"},
            json={"email": "tienda3@enviali.local", "nombre": "Tienda 3", "password": "clave_segura_3", "rol": "TIENDA"},
        )
        assert sin_tienda.status_code == 400

        tok_chofer2 = _login(client, "chofer2@enviali.local", "clave_segura_2")
        assert tok_chofer2


def test_rbac_multitenant_doble_check_y_validacion_otp(tmp_path: Path) -> None:
    """Valida matriz RBAC completa, doble check en depósito, OTP obligatorio y no repudio."""
    app = create_app(
        f"sqlite:///{tmp_path / 'seg_rbac.db'}",
        enable_registry_heartbeat=False,
        publisher=lambda _ev: True,
        jwt_secret=TEST_SECRET,
    )
    with TestClient(app) as client:
        tok_admin = _login(client, "admin@enviali.local", "admin123")
        tok_t1 = _login(client, "tienda1@enviali.local", "tienda123")
        tok_t2 = _login(client, "tienda2@enviali.local", "tienda234")
        tok_chofer = _login(client, "chofer@enviali.local", "chofer123")

        h_admin = {"Authorization": f"Bearer {tok_admin}"}
        h_t1 = {"Authorization": f"Bearer {tok_t1}"}
        h_t2 = {"Authorization": f"Bearer {tok_t2}"}
        h_chofer = {"Authorization": f"Bearer {tok_chofer}"}

        envio_req = {
            "tienda_id": "tienda-1",
            "orden_externa_id": "ORD-SEC-01",
            "zona_codigo": 2,
            "largo_cm": 30,
            "ancho_cm": 20,
            "alto_cm": 15,
            "peso_real_kg": 1.5,
        }

        # Sin token -> 401; CHOFER -> 403; tienda-2 intentando crear para tienda-1 -> 403.
        assert client.post("/api/v1/envios", json=envio_req).status_code == 401
        assert client.post("/api/v1/envios", headers=h_chofer, json=envio_req).status_code == 403
        assert client.post("/api/v1/envios", headers=h_t2, json=envio_req).status_code == 403

        # Alta legítima por tienda-1.
        creado = client.post("/api/v1/envios", headers=h_t1, json=envio_req)
        assert creado.status_code == 201
        code = creado.json()["tracking_code"]
        otp_real = creado.json()["otp_pin"]
        assert len(otp_real) == 4 and otp_real.isdigit()
        assert "otp_hash" not in creado.json()

        # Aislamiento en GET /api/v1/envios: tienda-2 no ve envíos de tienda-1; ADMIN/CHOFER sí.
        assert client.get("/api/v1/envios").status_code == 401
        assert client.get("/api/v1/envios", headers=h_t2).json() == []
        assert len(client.get("/api/v1/envios", headers=h_t1).json()) == 1
        assert len(client.get("/api/v1/envios", headers=h_admin).json()) == 1

        # Etapa 1 despacho: solo tienda-1 (o ADMIN). CHOFER y tienda-2 reciben 403.
        assert client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=h_chofer,
            json={"nuevo_estado": "DESPACHADO_TIENDA", "version_esperada": 1},
        ).status_code == 403
        assert client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=h_t2,
            json={"nuevo_estado": "DESPACHADO_TIENDA", "version_esperada": 1},
        ).status_code == 403

        despacho = client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=h_t1,
            json={
                "nuevo_estado": "DESPACHADO_TIENDA",
                "version_esperada": 1,
                "actor_rol": "ADMIN",  # debe ignorarse por no repudio
            },
        )
        assert despacho.status_code == 200
        assert despacho.json()["version"] == 2

        # Etapa 2 doble check físico en depósito (EN_TRANSITO): TIENDA -> 403; CHOFER -> 200.
        assert client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=h_t1,
            json={"nuevo_estado": "EN_TRANSITO", "version_esperada": 2},
        ).status_code == 403

        doble_check = client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=h_chofer,
            json={
                "nuevo_estado": "EN_TRANSITO",
                "version_esperada": 2,
                "ultima_ubicacion": "Depósito Central Enviali",
                "actor_rol": "TIENDA",  # debe ignorarse por no repudio
            },
        )
        assert doble_check.status_code == 200
        assert doble_check.json()["version"] == 3
        assert doble_check.json()["estado"] == "EN_TRANSITO"

        # Etapa 3 entrega con OTP obligatorio.
        assert client.post(
            f"/api/v1/envios/{code}/entregar",
            headers=h_t1,
            json={"version_esperada": 3, "otp_pin": otp_real},
        ).status_code == 403

        sin_otp = client.patch(
            f"/api/v1/envios/{code}/estado",
            headers=h_chofer,
            json={"nuevo_estado": "ENTREGADO", "version_esperada": 3},
        )
        assert sin_otp.status_code == 403
        assert sin_otp.json()["detail"]["error"] == "invalid_otp"

        otp_incorrecto = "0000" if otp_real != "0000" else "9999"
        pin_malo = client.post(
            f"/api/v1/envios/{code}/entregar",
            headers=h_chofer,
            json={"version_esperada": 3, "otp_pin": otp_incorrecto},
        )
        assert pin_malo.status_code == 403
        assert pin_malo.json()["detail"]["error"] == "invalid_otp"

        entregado = client.post(
            f"/api/v1/envios/{code}/entregar",
            headers=h_chofer,
            json={"version_esperada": 3, "otp_pin": otp_real},
        )
        assert entregado.status_code == 200
        assert entregado.json()["estado"] == "ENTREGADO"
        assert entregado.json()["version"] == 4

        # Tracking público nunca expone otp_hash y conserva actor_rol real del JWT.
        detalle = client.get(f"/api/v1/envios/{code}")
        assert detalle.status_code == 200
        detalle_json = detalle.json()
        assert "otp_hash" not in detalle_json
        roles_historial = [h["actor_rol"] for h in detalle_json["historial"]]
        assert roles_historial == ["TIENDA", "TIENDA", "CHOFER", "CHOFER"]

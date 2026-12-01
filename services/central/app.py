"""Servicio FastAPI del Nodo Central de Enviali (Módulos 2–6: Patrones y Escalabilidad)."""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import json
import logging
import os
import secrets
import socket
import uuid

import bcrypt
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel, Field
import redis
import redis.asyncio as redis_async
from redis.exceptions import RedisError
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    create_engine,
    func,
    select,
    text,
    update,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

logger = logging.getLogger("enviali.central")

SERVICE_VERSION = "0.6.0"
BOOTSTRAP_ADVISORY_LOCK_ID = 918273645
JWT_ALGORITHM = "HS256"
DEFAULT_JWT_SECRET = "enviali-dev-jwt-secret-key-min-32-bytes"
ROLES_VALIDOS: frozenset[str] = frozenset({"ADMIN", "TIENDA", "CHOFER"})

TRANSICIONES_VALIDAS: dict[str, set[str]] = {
    "CREADO": {"DESPACHADO_TIENDA"},
    "DESPACHADO_TIENDA": {"EN_TRANSITO"},
    "EN_TRANSITO": {"ENTREGADO"},
    "ENTREGADO": set(),
}
ESTADOS_VALIDOS: frozenset[str] = frozenset(TRANSICIONES_VALIDAS.keys())

OPENAPI_TAGS = [
    {"name": "Health", "description": "Sondas de liveness, readiness y estado del nodo."},
    {"name": "Seguridad", "description": "Autenticación JWT Bearer, identidades y control de acceso RBAC."},
    {"name": "Tarifas", "description": "Cotización volumétrica y zonal síncrona."},
    {"name": "Envíos", "description": "Alta, consulta, doble check, OTP/PIN y transición optimista de envíos."},
    {"name": "Service Registry", "description": "Descubrimiento dinámico de instancias en Redis."},
    {"name": "Resiliencia", "description": "Métricas del Proxy de Caché en Redis y escalado horizontal."},
]


class Base(DeclarativeBase):
    """Base declarativa ORM para el Nodo Central."""


class Usuario(Base):
    """Identidad autenticada en PostgreSQL con rol RBAC y vínculo opcional a tienda."""

    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    rol: Mapped[str] = mapped_column(String(20), nullable=False)
    tienda_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TarifaZona(Base):
    """Matriz tarifaria por zona geográfica almacenada en PostgreSQL."""

    __tablename__ = "tarifas_zona"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zona_codigo: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    nombre_zona: Mapped[str] = mapped_column(String(80), nullable=False)
    tarifa_base: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    multiplicador: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    precio_por_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)


class Envio(Base):
    """Agregado raíz de envíos con control optimista por versión."""

    __tablename__ = "envios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tracking_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    tienda_id: Mapped[str] = mapped_column(String(40), nullable=False)
    orden_externa_id: Mapped[str] = mapped_column(String(64), nullable=False)
    zona_codigo: Mapped[int] = mapped_column(Integer, nullable=False)
    largo_cm: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    ancho_cm: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    alto_cm: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    peso_real_kg: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False)
    peso_volumetrico_kg: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False)
    peso_facturable_kg: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False)
    costo_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    estado: Mapped[str] = mapped_column(String(32), nullable=False, default="CREADO")
    ultima_ubicacion: Mapped[str] = mapped_column(String(120), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class HistorialEstado(Base):
    """Bitácora inmutable de transiciones de estado de un envío."""

    __tablename__ = "historial_estados"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    envio_id: Mapped[int] = mapped_column(ForeignKey("envios.id"), index=True, nullable=False)
    estado_anterior: Mapped[str | None] = mapped_column(String(32), nullable=True)
    estado_nuevo: Mapped[str] = mapped_column(String(32), nullable=False)
    version_resultante: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_rol: Mapped[str] = mapped_column(String(32), nullable=False)
    observacion: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


SEED_TARIFAS: tuple[tuple[int, str, Decimal, Decimal, Decimal], ...] = (
    (1, "Córdoba Capital", Decimal("2500.00"), Decimal("1.00"), Decimal("800.00")),
    (2, "Interior / Gran Córdoba", Decimal("3500.00"), Decimal("1.25"), Decimal("1000.00")),
    (3, "Nacional", Decimal("5000.00"), Decimal("1.60"), Decimal("1300.00")),
)


class LoginRequest(BaseModel):
    """Credenciales para emisión de token JWT Bearer."""

    email: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=4, max_length=128)


class UsuarioCreateRequest(BaseModel):
    """Solicitud de alta de usuario por perfil ADMIN."""

    email: str = Field(min_length=3, max_length=120)
    nombre: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    rol: str = Field(min_length=4, max_length=20)
    tienda_id: str | None = Field(default=None, max_length=40)


class UsuarioResponse(BaseModel):
    """Representación pública de identidad autenticada (sin hash de clave)."""

    id: int
    email: str
    nombre: str
    rol: str
    tienda_id: str | None = None
    activo: bool
    created_at: str


class TokenResponse(BaseModel):
    """Respuesta de login exitoso con token JWT Bearer."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UsuarioResponse


class CotizacionRequest(BaseModel):
    """Solicitud síncrona de cálculo tarifario volumétrico y zonal."""

    largo_cm: Decimal = Field(gt=0)
    ancho_cm: Decimal = Field(gt=0)
    alto_cm: Decimal = Field(gt=0)
    peso_real_kg: Decimal = Field(gt=0)
    zona_codigo: int = Field(ge=1, le=3)


class EnvioCreateRequest(BaseModel):
    """Solicitud síncrona de alta de envío tras confirmación comercial."""

    tienda_id: str = Field(min_length=2, max_length=40)
    orden_externa_id: str = Field(min_length=1, max_length=64)
    zona_codigo: int = Field(ge=1, le=3)
    largo_cm: Decimal = Field(gt=0)
    ancho_cm: Decimal = Field(gt=0)
    alto_cm: Decimal = Field(gt=0)
    peso_real_kg: Decimal = Field(gt=0)
    ultima_ubicacion: str = Field(default="Depósito Origen Tienda", min_length=2, max_length=120)


class EstadoUpdateRequest(BaseModel):
    """Mutación de estado protegida por JWT, RBAC, versión optimista y OTP para entrega."""

    nuevo_estado: str = Field(min_length=3, max_length=32)
    version_esperada: int = Field(ge=1)
    actor_rol: str | None = Field(default=None, min_length=2, max_length=32)
    ultima_ubicacion: str | None = Field(default=None, max_length=120)
    observacion: str = Field(default="", max_length=240)
    otp_pin: str | None = Field(default=None, pattern=r"^\d{4}$")


class EntregarEnvioRequest(BaseModel):
    """Confirmación presencial de entrega mediante OTP/PIN de 4 dígitos y control optimista."""

    version_esperada: int = Field(ge=1)
    otp_pin: str = Field(pattern=r"^\d{4}$")
    ultima_ubicacion: str | None = Field(default=None, max_length=120)
    observacion: str = Field(default="", max_length=240)


class HealthLiveResponse(BaseModel):
    """Respuesta liviana de liveness sin consultar dependencias externas."""

    status: str
    service: str
    hostname: str


class HealthResponse(BaseModel):
    """Respuesta de salud y readiness con verificación real de PostgreSQL."""

    status: str
    service: str
    hostname: str
    db_engine: str
    tarifas_count: int
    envios_count: int


class InfoResponse(BaseModel):
    """Metadata arquitectónica y versión del contrato del Nodo Central."""

    service: str
    role: str
    execution_model: str
    hostname: str
    db_engine: str
    network: str
    version: str = SERVICE_VERSION


class CotizacionResponse(BaseModel):
    """Resultado formal de cotización volumétrica y zonal."""

    zona_codigo: int
    nombre_zona: str
    peso_real_kg: float
    peso_volumetrico_kg: float
    peso_facturable_kg: float
    tarifa_base: float
    multiplicador: float
    precio_por_kg: float
    costo_total: float


class EnvioResponse(BaseModel):
    """Representación pública de un envío registrado en Central."""

    id: int
    tracking_code: str
    tienda_id: str
    orden_externa_id: str
    zona_codigo: int
    peso_real_kg: float
    peso_volumetrico_kg: float
    peso_facturable_kg: float
    costo_total: float
    estado: str
    ultima_ubicacion: str
    version: int
    created_at: str
    updated_at: str


class EnvioCreateResponse(EnvioResponse):
    """Respuesta de alta de envío con OTP generado y confirmación Pub/Sub."""

    otp_pin: str
    evento_publicado: bool


class EnvioUpdateResponse(EnvioResponse):
    """Respuesta de transición de estado con confirmación Pub/Sub."""

    evento_publicado: bool


class HistorialItemResponse(BaseModel):
    """Entrada individual de la bitácora de transiciones de estado."""

    estado_anterior: str | None
    estado_nuevo: str
    version_resultante: int
    actor_rol: str
    observacion: str
    timestamp: str


class EnvioDetalleResponse(EnvioResponse):
    """Detalle de envío incluyendo historial completo de estados."""

    historial: list[HistorialItemResponse]


class RegistryInstanceResponse(BaseModel):
    """Instancia activa descubierta en el Service Registry de Redis."""

    service: str
    instance_id: str
    url: str
    gateway_path: str
    docs_url: str
    status: str
    version: str
    metadata: dict[str, object] = Field(default_factory=dict)
    registered_at: str
    last_heartbeat: str
    ttl_seconds: int


class RegistryListResponse(BaseModel):
    """Listado global de instancias activas en el Service Registry."""

    source: str
    total: int
    services: list[RegistryInstanceResponse]


class ServiceDiscoveryResponse(BaseModel):
    """Instancias activas descubiertas para un nombre de servicio específico."""

    service: str
    total: int
    instances: list[RegistryInstanceResponse]


class CacheStatusResponse(BaseModel):
    """Métricas compartidas del Proxy de Caché en Redis y réplica que respondió."""

    enabled: bool
    ttl_seconds: int
    hits: int
    misses: int
    hit_ratio: float
    invalidations: int
    instance_id: str


class _RedisCacheProxy:
    """Proxy de caché en Redis con TTL acotado, invalidación y contadores de cluster."""

    _HITS_KEY = "enviali:cache:metrics:hits"
    _MISSES_KEY = "enviali:cache:metrics:misses"
    _INVALIDATIONS_KEY = "enviali:cache:metrics:invalidations"

    def __init__(self, redis_url: str | None, ttl_seconds: int, client: object | None = None) -> None:
        self.ttl_seconds = max(ttl_seconds, 1)
        self._owned_client = False
        if client is not None:
            self._client = client
        elif redis_url:
            self._client = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
            )
            self._owned_client = True
        else:
            self._client = None

    @property
    def enabled(self) -> bool:
        return self._client is not None

    def get_json(self, key: str) -> dict[str, object] | None:
        if self._client is None:
            return None
        try:
            raw = self._client.get(key)
            if isinstance(raw, str):
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    self._client.incr(self._HITS_KEY)
                    return parsed
            self._client.incr(self._MISSES_KEY)
        except (RedisError, OSError, ValueError) as exc:
            logger.warning("Lectura de caché Redis omitida (%s): %s", key, exc)
        return None

    def set_json(self, key: str, payload: dict[str, object]) -> None:
        if self._client is None:
            return
        try:
            self._client.setex(key, self.ttl_seconds, json.dumps(payload))
        except (RedisError, OSError, TypeError, ValueError) as exc:
            logger.warning("Escritura de caché Redis omitida (%s): %s", key, exc)

    def invalidate(self, key: str) -> None:
        if self._client is None:
            return
        try:
            self._client.delete(key)
            self._client.incr(self._INVALIDATIONS_KEY)
        except (RedisError, OSError) as exc:
            logger.warning("Invalidación de caché Redis omitida (%s): %s", key, exc)

    def stats(self, instance_id: str) -> dict[str, object]:
        if self._client is None:
            return {
                "enabled": False,
                "ttl_seconds": self.ttl_seconds,
                "hits": 0,
                "misses": 0,
                "hit_ratio": 0.0,
                "invalidations": 0,
                "instance_id": instance_id,
            }
        try:
            values = self._client.mget(self._HITS_KEY, self._MISSES_KEY, self._INVALIDATIONS_KEY)
            hits = int(values[0] or 0)
            misses = int(values[1] or 0)
            invalidations = int(values[2] or 0)
            total = hits + misses
            hit_ratio = round(hits / total, 4) if total > 0 else 0.0
            return {
                "enabled": True,
                "ttl_seconds": self.ttl_seconds,
                "hits": hits,
                "misses": misses,
                "hit_ratio": hit_ratio,
                "invalidations": invalidations,
                "instance_id": instance_id,
            }
        except (RedisError, OSError, ValueError) as exc:
            logger.warning("Consulta de métricas de caché Redis omitida: %s", exc)
            return {
                "enabled": False,
                "ttl_seconds": self.ttl_seconds,
                "hits": 0,
                "misses": 0,
                "hit_ratio": 0.0,
                "invalidations": 0,
                "instance_id": instance_id,
            }

    def close(self) -> None:
        if self._owned_client and self._client is not None:
            with suppress(Exception):
                self._client.close()


def _hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(plain: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def _serializar_usuario(usuario: Usuario) -> dict[str, object]:
    return {
        "id": usuario.id,
        "email": usuario.email,
        "nombre": usuario.nombre,
        "rol": usuario.rol,
        "tienda_id": usuario.tienda_id,
        "activo": usuario.activo,
        "created_at": usuario.created_at.isoformat(),
    }


def _build_seed_usuarios() -> tuple[tuple[str, str, str, str, str | None], ...]:
    return (
        ("admin@enviali.local", "Administrador Enviali", os.getenv("ADMIN_PASSWORD", "admin123"), "ADMIN", None),
        ("tienda1@enviali.local", "Tienda 1 - Indumentaria", os.getenv("TIENDA1_PASSWORD", "tienda123"), "TIENDA", "tienda-1"),
        ("tienda2@enviali.local", "Tienda 2 - Alimentos", os.getenv("TIENDA2_PASSWORD", "tienda234"), "TIENDA", "tienda-2"),
        ("chofer@enviali.local", "Chofer Logística Enviali", os.getenv("CHOFER_PASSWORD", "chofer123"), "CHOFER", None),
    )


def _calcular_cotizacion(
    tarifa: TarifaZona,
    largo_cm: Decimal,
    ancho_cm: Decimal,
    alto_cm: Decimal,
    peso_real_kg: Decimal,
) -> dict[str, str | int | float]:
    volumetrico = ((largo_cm * ancho_cm * alto_cm) / Decimal("5000")).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP
    )
    peso_real = peso_real_kg.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    facturable = max(peso_real, volumetrico)
    costo = ((tarifa.tarifa_base + facturable * tarifa.precio_por_kg) * tarifa.multiplicador).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return {
        "zona_codigo": tarifa.zona_codigo,
        "nombre_zona": tarifa.nombre_zona,
        "peso_real_kg": float(peso_real),
        "peso_volumetrico_kg": float(volumetrico),
        "peso_facturable_kg": float(facturable),
        "tarifa_base": float(tarifa.tarifa_base),
        "multiplicador": float(tarifa.multiplicador),
        "precio_por_kg": float(tarifa.precio_por_kg),
        "costo_total": float(costo),
    }


def _serializar_envio(envio: Envio) -> dict[str, object]:
    return {
        "id": envio.id,
        "tracking_code": envio.tracking_code,
        "tienda_id": envio.tienda_id,
        "orden_externa_id": envio.orden_externa_id,
        "zona_codigo": envio.zona_codigo,
        "peso_real_kg": float(envio.peso_real_kg),
        "peso_volumetrico_kg": float(envio.peso_volumetrico_kg),
        "peso_facturable_kg": float(envio.peso_facturable_kg),
        "costo_total": float(envio.costo_total),
        "estado": envio.estado,
        "ultima_ubicacion": envio.ultima_ubicacion,
        "version": envio.version,
        "created_at": envio.created_at.isoformat(),
        "updated_at": envio.updated_at.isoformat(),
    }


def _build_redis_publisher(redis_url: str | None, channel: str) -> Callable[[dict[str, object]], bool]:
    if not redis_url:
        return lambda _event: False

    def _publish(event: dict[str, object]) -> bool:
        try:
            client = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            try:
                client.publish(channel, json.dumps(event))
            finally:
                client.close()
            return True
        except (RedisError, OSError) as exc:
            logger.warning("No se pudo publicar evento en Redis Pub/Sub: %s", exc)
            return False

    return _publish


async def _scan_registry(client: object, pattern: str) -> list[dict[str, object]]:
    """Escanea claves del Service Registry en Redis sin bloquear el servidor."""
    instances: list[dict[str, object]] = []
    async for key in client.scan_iter(match=pattern):
        raw_value = await client.get(key)
        if not isinstance(raw_value, str):
            continue
        try:
            data = json.loads(raw_value)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        ttl_val = await client.ttl(key)
        data["ttl_seconds"] = max(int(ttl_val), 0) if ttl_val is not None else 0
        instances.append(data)
    instances.sort(key=lambda item: (str(item.get("service", "")), str(item.get("instance_id", ""))))
    return instances


def create_app(
    database_url: str | None = None,
    redis_url: str | None = None,
    publisher: Callable[[dict[str, object]], bool] | None = None,
    enable_registry_heartbeat: bool | None = None,
    registry_client: object | None = None,
    jwt_secret: str | None = None,
    jwt_expire_minutes: int | None = None,
    cache_client: object | None = None,
    cache_ttl_seconds: int | None = None,
) -> FastAPI:
    """Construye la aplicación FastAPI del Nodo Central conectada a su BD aislada."""
    url = database_url or os.getenv("DATABASE_URL", "sqlite:///./central_local.db")
    connect_args = {"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {}
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    resolved_redis_url = redis_url if redis_url is not None else os.getenv("REDIS_URL", "").strip()
    resolved_channel = os.getenv("REDIS_CHANNEL", "enviali:eventos:envios").strip() or "enviali:eventos:envios"
    publish_event = publisher or _build_redis_publisher(resolved_redis_url, resolved_channel)
    ttl_seconds = max(int(os.getenv("REGISTRY_TTL_SECONDS", "15")), 3)
    heartbeat_seconds = max(int(os.getenv("REGISTRY_HEARTBEAT_SECONDS", "5")), 1)
    advertise_url = os.getenv("SERVICE_ADVERTISE_URL", "http://central:8000").strip() or "http://central:8000"
    run_registry = bool(resolved_redis_url) if enable_registry_heartbeat is None else enable_registry_heartbeat
    resolved_cache_ttl = max(
        int(cache_ttl_seconds if cache_ttl_seconds is not None else os.getenv("CACHE_TTL_SECONDS", "60")),
        1,
    )
    cache_proxy = _RedisCacheProxy(resolved_redis_url, resolved_cache_ttl, client=cache_client)

    raw_jwt_secret = jwt_secret if jwt_secret is not None else os.getenv("JWT_SECRET", DEFAULT_JWT_SECRET)
    resolved_jwt_secret = raw_jwt_secret.strip() or DEFAULT_JWT_SECRET
    resolved_jwt_expire_minutes = max(
        int(jwt_expire_minutes if jwt_expire_minutes is not None else os.getenv("JWT_EXPIRE_MINUTES", "60")),
        1,
    )

    bearer_scheme = HTTPBearer(auto_error=False)

    def _create_access_token(usuario: Usuario) -> tuple[str, int]:
        now = datetime.now(timezone.utc)
        expires_in = resolved_jwt_expire_minutes * 60
        exp = now + timedelta(seconds=expires_in)
        payload = {
            "sub": usuario.email,
            "uid": usuario.id,
            "rol": usuario.rol,
            "tienda_id": usuario.tienda_id,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        token = jwt.encode(payload, resolved_jwt_secret, algorithm=JWT_ALGORITHM)
        return token, expires_in

    def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> Usuario:
        """Valida el token Bearer JWT y carga el usuario activo desde PostgreSQL."""
        auth_headers = {"WWW-Authenticate": "Bearer"}
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=401,
                detail="Autenticación Bearer JWT requerida",
                headers=auth_headers,
            )

        try:
            decoded = jwt.decode(
                credentials.credentials,
                resolved_jwt_secret,
                algorithms=[JWT_ALGORITHM],
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=401,
                detail="Token JWT inválido o expirado",
                headers=auth_headers,
            ) from exc

        email = decoded.get("sub")
        if not isinstance(email, str) or not email:
            raise HTTPException(status_code=401, detail="Token JWT inválido", headers=auth_headers)

        with session_factory() as session:
            usuario = session.scalar(select(Usuario).where(Usuario.email == email))
            if usuario is None or not usuario.activo:
                raise HTTPException(
                    status_code=401,
                    detail="Usuario inexistente o inactivo",
                    headers=auth_headers,
                )
            return usuario

    def require_roles(*allowed_roles: str) -> Callable[[Usuario], Usuario]:
        allowed_set = frozenset(allowed_roles)

        def _checker(current_user: Usuario = Depends(get_current_user)) -> Usuario:
            if current_user.rol not in allowed_set:
                raise HTTPException(
                    status_code=403,
                    detail=f"Permiso denegado para rol {current_user.rol}",
                )
            return current_user

        return _checker

    def _check_db_ready() -> tuple[int, int]:
        with session_factory() as session:
            session.execute(text("SELECT 1"))
            tarifas_count = session.scalar(select(func.count()).select_from(TarifaZona)) or 0
            envios_count = session.scalar(select(func.count()).select_from(Envio)) or 0
        return tarifas_count, envios_count

    async def _registry_loop(instance_id: str, reg_key: str) -> None:
        registered_at = datetime.now(timezone.utc).isoformat()
        while True:
            client = None
            try:
                try:
                    await asyncio.to_thread(_check_db_ready)
                    is_ready = True
                except SQLAlchemyError:
                    is_ready = False

                client = redis_async.from_url(
                    resolved_redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                )
                if is_ready:
                    payload = {
                        "service": "central",
                        "instance_id": instance_id,
                        "url": advertise_url,
                        "gateway_path": "/api/v1",
                        "docs_url": "/docs",
                        "status": "ready",
                        "version": SERVICE_VERSION,
                        "metadata": {"role": "central-core", "tls": advertise_url.startswith("https://")},
                        "registered_at": registered_at,
                        "last_heartbeat": datetime.now(timezone.utc).isoformat(),
                    }
                    await client.set(reg_key, json.dumps(payload), ex=ttl_seconds)
                else:
                    await client.delete(reg_key)
            except asyncio.CancelledError:
                raise
            except (RedisError, OSError) as exc:
                logger.warning("Heartbeat Service Registry (central) omitido: %s", exc)
            finally:
                if client is not None:
                    with suppress(Exception):
                        await client.aclose()
            await asyncio.sleep(heartbeat_seconds)

    def _bootstrap_db() -> None:
        Base.metadata.create_all(bind=engine)
        ahora = datetime.now(timezone.utc)
        with session_factory() as session:
            existentes_tarifas = set(session.scalars(select(TarifaZona.zona_codigo)))
            faltantes_tarifas = [
                TarifaZona(
                    zona_codigo=codigo,
                    nombre_zona=nombre,
                    tarifa_base=base,
                    multiplicador=mult,
                    precio_por_kg=por_kg,
                )
                for codigo, nombre, base, mult, por_kg in SEED_TARIFAS
                if codigo not in existentes_tarifas
            ]
            if faltantes_tarifas:
                session.add_all(faltantes_tarifas)

            existentes_emails = set(session.scalars(select(Usuario.email)))
            faltantes_usuarios = [
                Usuario(
                    email=email,
                    nombre=nombre,
                    password_hash=_hash_password(plain_pw),
                    rol=rol,
                    tienda_id=tid,
                    activo=True,
                    created_at=ahora,
                )
                for email, nombre, plain_pw, rol, tid in _build_seed_usuarios()
                if email not in existentes_emails
            ]
            if faltantes_usuarios:
                session.add_all(faltantes_usuarios)

            if faltantes_tarifas or faltantes_usuarios:
                session.commit()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        if engine.dialect.name == "postgresql":
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as lock_conn:
                lock_conn.execute(text(f"SELECT pg_advisory_lock({BOOTSTRAP_ADVISORY_LOCK_ID})"))
                try:
                    _bootstrap_db()
                finally:
                    with suppress(Exception):
                        lock_conn.execute(text(f"SELECT pg_advisory_unlock({BOOTSTRAP_ADVISORY_LOCK_ID})"))
        else:
            _bootstrap_db()

        instance_id = socket.gethostname()
        reg_key = f"enviali:registry:central:{instance_id}"
        registry_task: asyncio.Task[None] | None = None
        if run_registry and resolved_redis_url:
            registry_task = asyncio.create_task(_registry_loop(instance_id, reg_key))

        try:
            yield
        finally:
            if registry_task is not None:
                registry_task.cancel()
                with suppress(asyncio.CancelledError):
                    await registry_task
                if resolved_redis_url:
                    cleanup_client = redis_async.from_url(
                        resolved_redis_url,
                        decode_responses=True,
                        socket_connect_timeout=1.0,
                        socket_timeout=1.0,
                    )
                    with suppress(Exception):
                        await cleanup_client.delete(reg_key)
                    with suppress(Exception):
                        await cleanup_client.aclose()
            cache_proxy.close()
            engine.dispose()

    application = FastAPI(
        title="Enviali - Nodo Central",
        description=(
            "API REST del Nodo Central de Enviali: tarifas, envíos, control optimista, "
            "Service Registry y seguridad JWT/RBAC con verificación OTP/PIN."
        ),
        version=SERVICE_VERSION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    application.state.engine = engine

    @application.get("/health/live", response_model=HealthLiveResponse, tags=["Health"])
    def health_live() -> dict[str, str]:
        """Verifica que el proceso HTTP esté vivo sin consultar PostgreSQL."""
        return {
            "status": "alive",
            "service": "central",
            "hostname": socket.gethostname(),
        }

    @application.get("/health/ready", response_model=HealthResponse, tags=["Health"])
    def health_ready() -> dict[str, str | int]:
        """Verifica conectividad real con PostgreSQL para recibir tráfico."""
        try:
            tarifas_count, envios_count = _check_db_ready()
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=503, detail="database unavailable") from exc

        return {
            "status": "ready",
            "service": "central",
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "tarifas_count": tarifas_count,
            "envios_count": envios_count,
        }

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    def health() -> dict[str, str | int]:
        """Verifica conectividad real contra la BD y devuelve metadata del nodo."""
        try:
            tarifas_count, envios_count = _check_db_ready()
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=503, detail="database unavailable") from exc

        return {
            "status": "ok",
            "service": "central",
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "tarifas_count": tarifas_count,
            "envios_count": envios_count,
        }

    @application.get("/info", response_model=InfoResponse, tags=["Health"])
    def info() -> dict[str, str]:
        """Expone información básica del nodo y su modelo de ejecución."""
        return {
            "service": "central",
            "role": "Nodo Central Enviali",
            "execution_model": "microservicios",
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "network": "enviali-net",
            "version": SERVICE_VERSION,
        }

    @application.post(
        "/api/v1/auth/login",
        response_model=TokenResponse,
        responses={401: {"description": "Credenciales inválidas o usuario inactivo"}},
        tags=["Seguridad"],
    )
    def auth_login(payload: LoginRequest) -> dict[str, object]:
        """Autentica credenciales contra bcrypt y emite un JWT Bearer HS256."""
        email_norm = payload.email.strip().lower()
        with session_factory() as session:
            usuario = session.scalar(select(Usuario).where(Usuario.email == email_norm))
            if usuario is None or not usuario.activo or not _verify_password(payload.password, usuario.password_hash):
                raise HTTPException(
                    status_code=401,
                    detail="Credenciales inválidas",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            token, expires_in = _create_access_token(usuario)
            return {
                "access_token": token,
                "token_type": "bearer",
                "expires_in": expires_in,
                "user": _serializar_usuario(usuario),
            }

    @application.get(
        "/api/v1/auth/me",
        response_model=UsuarioResponse,
        responses={401: {"description": "Token ausente, inválido o expirado"}},
        tags=["Seguridad"],
    )
    def auth_me(current_user: Usuario = Depends(get_current_user)) -> dict[str, object]:
        """Devuelve el perfil autenticado asociado al JWT vigente."""
        return _serializar_usuario(current_user)

    @application.post(
        "/api/v1/auth/usuarios",
        status_code=201,
        response_model=UsuarioResponse,
        responses={
            400: {"description": "Rol o tienda_id inválidos"},
            401: {"description": "Token ausente o inválido"},
            403: {"description": "Requiere rol ADMIN"},
            409: {"description": "Email ya registrado"},
        },
        tags=["Seguridad"],
    )
    def crear_usuario(
        payload: UsuarioCreateRequest,
        _admin: Usuario = Depends(require_roles("ADMIN")),
    ) -> dict[str, object]:
        """Registra una nueva identidad operativa (exclusivo ADMIN)."""
        rol_norm = payload.rol.strip().upper()
        if rol_norm not in ROLES_VALIDOS:
            raise HTTPException(status_code=400, detail=f"Rol inválido: {payload.rol}")

        tienda_norm = payload.tienda_id.strip() if payload.tienda_id else None
        if rol_norm == "TIENDA" and not tienda_norm:
            raise HTTPException(status_code=400, detail="tienda_id es obligatorio para el rol TIENDA")
        if rol_norm != "TIENDA":
            tienda_norm = None

        email_norm = payload.email.strip().lower()
        ahora = datetime.now(timezone.utc)
        with session_factory() as session:
            existente = session.scalar(select(Usuario).where(Usuario.email == email_norm))
            if existente is not None:
                raise HTTPException(status_code=409, detail=f"El usuario {email_norm} ya existe")

            nuevo = Usuario(
                email=email_norm,
                nombre=payload.nombre.strip(),
                password_hash=_hash_password(payload.password),
                rol=rol_norm,
                tienda_id=tienda_norm,
                activo=True,
                created_at=ahora,
            )
            session.add(nuevo)
            session.commit()
            session.refresh(nuevo)
            return _serializar_usuario(nuevo)

    @application.post(
        "/api/v1/cotizar",
        response_model=CotizacionResponse,
        responses={404: {"description": "Zona tarifaria no encontrada"}},
        tags=["Tarifas"],
    )
    def cotizar_envio(payload: CotizacionRequest) -> dict[str, str | int | float]:
        """Calcula tarifa síncrona comparando peso real vs. volumétrico con caché Redis."""
        cache_key = (
            f"enviali:cache:cotizar:{payload.zona_codigo}:"
            f"{payload.largo_cm.normalize()}:{payload.ancho_cm.normalize()}:"
            f"{payload.alto_cm.normalize()}:{payload.peso_real_kg.normalize()}"
        )
        cached = cache_proxy.get_json(cache_key)
        if cached is not None:
            return cached

        with session_factory() as session:
            tarifa = session.scalar(select(TarifaZona).where(TarifaZona.zona_codigo == payload.zona_codigo))
            if tarifa is None:
                raise HTTPException(status_code=404, detail="Zona tarifaria no encontrada")
            result = _calcular_cotizacion(
                tarifa,
                payload.largo_cm,
                payload.ancho_cm,
                payload.alto_cm,
                payload.peso_real_kg,
            )
            cache_proxy.set_json(cache_key, result)
            return result

    @application.post(
        "/api/v1/envios",
        status_code=201,
        response_model=EnvioCreateResponse,
        responses={
            401: {"description": "Token ausente o inválido"},
            403: {"description": "Rol o tienda_id no autorizado"},
            404: {"description": "Zona tarifaria no encontrada"},
        },
        tags=["Envíos"],
    )
    def crear_envio(
        payload: EnvioCreateRequest,
        current_user: Usuario = Depends(require_roles("TIENDA", "ADMIN")),
    ) -> dict[str, object]:
        """Registra un envío autenticado con versión inicial 1, OTP y evento Pub/Sub."""
        if current_user.rol == "TIENDA" and payload.tienda_id != current_user.tienda_id:
            raise HTTPException(
                status_code=403,
                detail="No autorizado a crear envíos para otra tienda",
            )

        ahora = datetime.now(timezone.utc)
        tracking_code = f"ENV-{uuid.uuid4().hex[:8].upper()}"
        otp_pin = f"{secrets.randbelow(10000):04d}"
        otp_hash = hashlib.sha256(otp_pin.encode("utf-8")).hexdigest()

        with session_factory() as session:
            tarifa = session.scalar(select(TarifaZona).where(TarifaZona.zona_codigo == payload.zona_codigo))
            if tarifa is None:
                raise HTTPException(status_code=404, detail="Zona tarifaria no encontrada")

            cot = _calcular_cotizacion(
                tarifa,
                payload.largo_cm,
                payload.ancho_cm,
                payload.alto_cm,
                payload.peso_real_kg,
            )
            envio = Envio(
                tracking_code=tracking_code,
                tienda_id=payload.tienda_id,
                orden_externa_id=payload.orden_externa_id,
                zona_codigo=payload.zona_codigo,
                largo_cm=payload.largo_cm,
                ancho_cm=payload.ancho_cm,
                alto_cm=payload.alto_cm,
                peso_real_kg=Decimal(str(cot["peso_real_kg"])),
                peso_volumetrico_kg=Decimal(str(cot["peso_volumetrico_kg"])),
                peso_facturable_kg=Decimal(str(cot["peso_facturable_kg"])),
                costo_total=Decimal(str(cot["costo_total"])),
                estado="CREADO",
                ultima_ubicacion=payload.ultima_ubicacion,
                otp_hash=otp_hash,
                version=1,
                created_at=ahora,
                updated_at=ahora,
            )
            session.add(envio)
            session.flush()
            session.add(
                HistorialEstado(
                    envio_id=envio.id,
                    estado_anterior=None,
                    estado_nuevo="CREADO",
                    version_resultante=1,
                    actor_rol=current_user.rol,
                    observacion=f"Envío registrado desde {payload.tienda_id} ({current_user.email})",
                    timestamp=ahora,
                )
            )
            session.commit()
            session.refresh(envio)

        evento = {
            "event_id": str(uuid.uuid4()),
            "tracking_code": envio.tracking_code,
            "tienda_id": envio.tienda_id,
            "orden_externa_id": envio.orden_externa_id,
            "estado": envio.estado,
            "version": envio.version,
            "ultima_ubicacion": envio.ultima_ubicacion,
            "timestamp": envio.updated_at.isoformat(),
        }
        publicado = publish_event(evento)
        res = _serializar_envio(envio)
        res["otp_pin"] = otp_pin
        res["evento_publicado"] = publicado
        return res

    @application.get(
        "/api/v1/envios",
        response_model=list[EnvioResponse],
        responses={
            401: {"description": "Token ausente o inválido"},
            403: {"description": "Rol sin permiso de listado"},
        },
        tags=["Envíos"],
    )
    def listar_envios(
        current_user: Usuario = Depends(require_roles("ADMIN", "CHOFER", "TIENDA")),
    ) -> list[dict[str, object]]:
        """Lista los últimos envíos filtrados según rol e identidad multi-tenant."""
        with session_factory() as session:
            stmt = select(Envio)
            if current_user.rol == "TIENDA":
                stmt = stmt.where(Envio.tienda_id == current_user.tienda_id)
            rows = session.scalars(stmt.order_by(Envio.id.desc()).limit(50)).all()
            return [_serializar_envio(e) for e in rows]

    @application.get(
        "/api/v1/envios/{tracking_code}",
        response_model=EnvioDetalleResponse,
        responses={404: {"description": "Envío no encontrado"}},
        tags=["Envíos"],
    )
    def obtener_envio(tracking_code: str) -> dict[str, object]:
        """Obtiene el estado actual y la bitácora histórica pública con caché Redis."""
        cache_key = f"enviali:cache:envio:{tracking_code}"
        cached = cache_proxy.get_json(cache_key)
        if cached is not None:
            return cached

        with session_factory() as session:
            envio = session.scalar(select(Envio).where(Envio.tracking_code == tracking_code))
            if envio is None:
                raise HTTPException(status_code=404, detail="Envío no encontrado")
            historial = session.scalars(
                select(HistorialEstado)
                .where(HistorialEstado.envio_id == envio.id)
                .order_by(HistorialEstado.id.asc())
            ).all()
            data = _serializar_envio(envio)
            data["historial"] = [
                {
                    "estado_anterior": h.estado_anterior,
                    "estado_nuevo": h.estado_nuevo,
                    "version_resultante": h.version_resultante,
                    "actor_rol": h.actor_rol,
                    "observacion": h.observacion,
                    "timestamp": h.timestamp.isoformat(),
                }
                for h in historial
            ]
            cache_proxy.set_json(cache_key, data)
            return data

    def _verificar_rbac_transicion(user: Usuario, actual: Envio, nuevo_estado: str) -> None:
        if nuevo_estado == "DESPACHADO_TIENDA":
            if user.rol == "ADMIN":
                return
            if user.rol == "TIENDA" and user.tienda_id == actual.tienda_id:
                return
            raise HTTPException(
                status_code=403,
                detail="Solo la tienda propietaria o ADMIN puede despachar este envío",
            )
        if nuevo_estado in {"EN_TRANSITO", "ENTREGADO"}:
            if user.rol in {"CHOFER", "ADMIN"}:
                return
            raise HTTPException(
                status_code=403,
                detail=f"Solo CHOFER o ADMIN puede ejecutar transición a {nuevo_estado}",
            )
        raise HTTPException(status_code=403, detail=f"Transición no autorizada para rol {user.rol}")

    def _aplicar_transicion_estado(
        tracking_code: str,
        nuevo_estado: str,
        version_esperada: int,
        current_user: Usuario,
        ultima_ubicacion: str | None = None,
        observacion: str = "",
        otp_pin: str | None = None,
    ) -> dict[str, object]:
        if nuevo_estado not in ESTADOS_VALIDOS:
            raise HTTPException(status_code=400, detail=f"Estado inválido: {nuevo_estado}")

        ahora = datetime.now(timezone.utc)
        with session_factory() as session:
            actual = session.scalar(select(Envio).where(Envio.tracking_code == tracking_code))
            if actual is None:
                raise HTTPException(status_code=404, detail="Envío no encontrado")

            _verificar_rbac_transicion(current_user, actual, nuevo_estado)

            if actual.version != version_esperada:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "version_conflict",
                        "message": "Conflicto de concurrencia: el envío fue modificado por otra operación",
                        "tracking_code": tracking_code,
                        "version_esperada": version_esperada,
                        "version_actual": actual.version,
                        "estado_actual": actual.estado,
                    },
                )

            permitidos = TRANSICIONES_VALIDAS.get(actual.estado, set())
            if nuevo_estado not in permitidos:
                raise HTTPException(
                    status_code=400,
                    detail=f"Transición no permitida: {actual.estado} -> {nuevo_estado}",
                )

            if nuevo_estado == "ENTREGADO":
                pin = (otp_pin or "").strip()
                pin_hash = hashlib.sha256(pin.encode("utf-8")).hexdigest() if pin else ""
                if not pin or not hmac.compare_digest(actual.otp_hash, pin_hash):
                    raise HTTPException(
                        status_code=403,
                        detail={
                            "error": "invalid_otp",
                            "message": "OTP/PIN de 4 dígitos requerido o inválido",
                        },
                    )

            nueva_ubicacion = ultima_ubicacion or actual.ultima_ubicacion
            stmt = (
                update(Envio)
                .where(Envio.tracking_code == tracking_code, Envio.version == version_esperada)
                .values(
                    estado=nuevo_estado,
                    version=Envio.version + 1,
                    ultima_ubicacion=nueva_ubicacion,
                    updated_at=ahora,
                )
            )
            result = session.execute(stmt)
            if result.rowcount == 0:
                session.rollback()
                refrescado = session.scalar(select(Envio).where(Envio.tracking_code == tracking_code))
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "version_conflict",
                        "message": "Conflicto de concurrencia: el envío fue modificado simultáneamente",
                        "tracking_code": tracking_code,
                        "version_esperada": version_esperada,
                        "version_actual": refrescado.version if refrescado else None,
                        "estado_actual": refrescado.estado if refrescado else None,
                    },
                )

            nueva_version = version_esperada + 1
            session.add(
                HistorialEstado(
                    envio_id=actual.id,
                    estado_anterior=actual.estado,
                    estado_nuevo=nuevo_estado,
                    version_resultante=nueva_version,
                    actor_rol=current_user.rol,
                    observacion=observacion or f"Transición a {nuevo_estado} ({current_user.email})",
                    timestamp=ahora,
                )
            )
            session.commit()
            actualizado = session.scalar(select(Envio).where(Envio.tracking_code == tracking_code))
            assert actualizado is not None

        cache_proxy.invalidate(f"enviali:cache:envio:{tracking_code}")

        evento = {
            "event_id": str(uuid.uuid4()),
            "tracking_code": actualizado.tracking_code,
            "tienda_id": actualizado.tienda_id,
            "orden_externa_id": actualizado.orden_externa_id,
            "estado": actualizado.estado,
            "version": actualizado.version,
            "ultima_ubicacion": actualizado.ultima_ubicacion,
            "timestamp": actualizado.updated_at.isoformat(),
        }
        publicado = publish_event(evento)
        res = _serializar_envio(actualizado)
        res["evento_publicado"] = publicado
        return res

    @application.patch(
        "/api/v1/envios/{tracking_code}/estado",
        response_model=EnvioUpdateResponse,
        responses={
            400: {"description": "Estado o transición inválida"},
            401: {"description": "Token ausente o inválido"},
            403: {"description": "Rol no autorizado o OTP/PIN inválido"},
            404: {"description": "Envío no encontrado"},
            409: {"description": "Conflicto de concurrencia por versión"},
        },
        tags=["Envíos"],
    )
    def actualizar_estado(
        tracking_code: str,
        payload: EstadoUpdateRequest,
        current_user: Usuario = Depends(get_current_user),
    ) -> dict[str, object]:
        """Actualiza estado aplicando RBAC, doble check, OTP en entrega y control optimista."""
        return _aplicar_transicion_estado(
            tracking_code=tracking_code,
            nuevo_estado=payload.nuevo_estado,
            version_esperada=payload.version_esperada,
            current_user=current_user,
            ultima_ubicacion=payload.ultima_ubicacion,
            observacion=payload.observacion,
            otp_pin=payload.otp_pin,
        )

    @application.post(
        "/api/v1/envios/{tracking_code}/entregar",
        response_model=EnvioUpdateResponse,
        responses={
            400: {"description": "Transición inválida hacia ENTREGADO"},
            401: {"description": "Token ausente o inválido"},
            403: {"description": "Requiere CHOFER/ADMIN y OTP/PIN válido de 4 dígitos"},
            404: {"description": "Envío no encontrado"},
            409: {"description": "Conflicto de concurrencia por versión"},
        },
        tags=["Envíos"],
    )
    def entregar_envio(
        tracking_code: str,
        payload: EntregarEnvioRequest,
        current_user: Usuario = Depends(require_roles("CHOFER", "ADMIN")),
    ) -> dict[str, object]:
        """Confirma la entrega final en destino verificando OTP/PIN de 4 dígitos y versión."""
        return _aplicar_transicion_estado(
            tracking_code=tracking_code,
            nuevo_estado="ENTREGADO",
            version_esperada=payload.version_esperada,
            current_user=current_user,
            ultima_ubicacion=payload.ultima_ubicacion or "Entregado en destino",
            observacion=payload.observacion or "Entrega validada con OTP/PIN",
            otp_pin=payload.otp_pin,
        )

    async def _query_registry(pattern: str) -> list[dict[str, object]]:
        if registry_client is not None:
            try:
                return await _scan_registry(registry_client, pattern)
            except (RedisError, OSError) as exc:
                raise HTTPException(status_code=503, detail="Service Registry Redis no disponible") from exc

        if not resolved_redis_url:
            raise HTTPException(status_code=503, detail="Service Registry Redis no configurado")

        client = redis_async.from_url(
            resolved_redis_url,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        try:
            return await _scan_registry(client, pattern)
        except (RedisError, OSError) as exc:
            raise HTTPException(status_code=503, detail="Service Registry Redis no disponible") from exc
        finally:
            with suppress(Exception):
                await client.aclose()

    @application.get(
        "/api/v1/registry",
        response_model=RegistryListResponse,
        responses={503: {"description": "Redis Service Registry no disponible"}},
        tags=["Service Registry"],
    )
    async def listar_registry() -> dict[str, object]:
        """Lista todas las instancias activas registradas en Redis con su TTL vigente."""
        services = await _query_registry("enviali:registry:*")
        return {"source": "redis_registry", "total": len(services), "services": services}

    @application.get(
        "/api/v1/registry/{service_name}",
        response_model=ServiceDiscoveryResponse,
        responses={
            404: {"description": "Servicio sin instancias activas"},
            503: {"description": "Redis Service Registry no disponible"},
        },
        tags=["Service Registry"],
    )
    async def descubrir_servicio(service_name: str) -> dict[str, object]:
        """Descubre las instancias activas en Redis para un servicio específico."""
        instances = await _query_registry(f"enviali:registry:{service_name}:*")
        if not instances:
            raise HTTPException(status_code=404, detail=f"Sin instancias activas para {service_name}")
        return {"service": service_name, "total": len(instances), "instances": instances}

    @application.get(
        "/api/v1/resiliencia/cache",
        response_model=CacheStatusResponse,
        tags=["Resiliencia"],
    )
    def estado_cache() -> dict[str, object]:
        """Expone métricas compartidas del Proxy de Caché Redis y la réplica que respondió."""
        return cache_proxy.stats(socket.gethostname())

    return application


app = create_app()

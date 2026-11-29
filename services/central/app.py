"""Servicio FastAPI del Nodo Central de Enviali (Módulos 2, 3 y 4 Middleware)."""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import logging
import os
import secrets
import socket
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import redis
import redis.asyncio as redis_async
from redis.exceptions import RedisError
from sqlalchemy import (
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

SERVICE_VERSION = "0.4.0"

TRANSICIONES_VALIDAS: dict[str, set[str]] = {
    "CREADO": {"DESPACHADO_TIENDA"},
    "DESPACHADO_TIENDA": {"EN_TRANSITO"},
    "EN_TRANSITO": {"ENTREGADO"},
    "ENTREGADO": set(),
}
ESTADOS_VALIDOS: frozenset[str] = frozenset(TRANSICIONES_VALIDAS.keys())

OPENAPI_TAGS = [
    {"name": "Health", "description": "Sondas de liveness, readiness y estado del nodo."},
    {"name": "Tarifas", "description": "Cotización volumétrica y zonal síncrona."},
    {"name": "Envíos", "description": "Alta, consulta y transición optimista de envíos."},
    {"name": "Service Registry", "description": "Descubrimiento dinámico de instancias en Redis."},
]


class Base(DeclarativeBase):
    """Base declarativa ORM para el Nodo Central."""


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
    """Mutación de estado protegida por control optimista de versión."""

    nuevo_estado: str = Field(min_length=3, max_length=32)
    version_esperada: int = Field(ge=1)
    actor_rol: str = Field(default="OPERADOR", min_length=2, max_length=32)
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
                        "metadata": {"role": "central-core"},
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

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        Base.metadata.create_all(bind=engine)
        with session_factory() as session:
            existentes = set(session.scalars(select(TarifaZona.zona_codigo)))
            faltantes = [
                TarifaZona(
                    zona_codigo=codigo,
                    nombre_zona=nombre,
                    tarifa_base=base,
                    multiplicador=mult,
                    precio_por_kg=por_kg,
                )
                for codigo, nombre, base, mult, por_kg in SEED_TARIFAS
                if codigo not in existentes
            ]
            if faltantes:
                session.add_all(faltantes)
                session.commit()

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
            engine.dispose()

    application = FastAPI(
        title="Enviali - Nodo Central",
        description="API REST del Nodo Central de Enviali: tarifas, envíos, control optimista y Service Registry.",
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
        "/api/v1/cotizar",
        response_model=CotizacionResponse,
        responses={404: {"description": "Zona tarifaria no encontrada"}},
        tags=["Tarifas"],
    )
    def cotizar_envio(payload: CotizacionRequest) -> dict[str, str | int | float]:
        """Calcula tarifa síncrona comparando peso real vs. volumétrico y zona."""
        with session_factory() as session:
            tarifa = session.scalar(select(TarifaZona).where(TarifaZona.zona_codigo == payload.zona_codigo))
            if tarifa is None:
                raise HTTPException(status_code=404, detail="Zona tarifaria no encontrada")
            return _calcular_cotizacion(
                tarifa,
                payload.largo_cm,
                payload.ancho_cm,
                payload.alto_cm,
                payload.peso_real_kg,
            )

    @application.post(
        "/api/v1/envios",
        status_code=201,
        response_model=EnvioCreateResponse,
        responses={404: {"description": "Zona tarifaria no encontrada"}},
        tags=["Envíos"],
    )
    def crear_envio(payload: EnvioCreateRequest) -> dict[str, object]:
        """Registra un envío con versión inicial 1, genera OTP y publica evento Pub/Sub."""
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
                    actor_rol="TIENDA",
                    observacion=f"Envío registrado desde {payload.tienda_id}",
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

    @application.get("/api/v1/envios", response_model=list[EnvioResponse], tags=["Envíos"])
    def listar_envios() -> list[dict[str, object]]:
        """Lista los últimos envíos registrados en PostgreSQL."""
        with session_factory() as session:
            rows = session.scalars(select(Envio).order_by(Envio.id.desc()).limit(50)).all()
            return [_serializar_envio(e) for e in rows]

    @application.get(
        "/api/v1/envios/{tracking_code}",
        response_model=EnvioDetalleResponse,
        responses={404: {"description": "Envío no encontrado"}},
        tags=["Envíos"],
    )
    def obtener_envio(tracking_code: str) -> dict[str, object]:
        """Obtiene el estado actual y la bitácora histórica de un envío."""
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
            return data

    @application.patch(
        "/api/v1/envios/{tracking_code}/estado",
        response_model=EnvioUpdateResponse,
        responses={
            400: {"description": "Estado o transición inválida"},
            404: {"description": "Envío no encontrado"},
            409: {"description": "Conflicto de concurrencia por versión"},
        },
        tags=["Envíos"],
    )
    def actualizar_estado(tracking_code: str, payload: EstadoUpdateRequest) -> dict[str, object]:
        """Actualiza estado usando control optimista por columna version (409 en colisión)."""
        if payload.nuevo_estado not in ESTADOS_VALIDOS:
            raise HTTPException(status_code=400, detail=f"Estado inválido: {payload.nuevo_estado}")

        ahora = datetime.now(timezone.utc)
        with session_factory() as session:
            actual = session.scalar(select(Envio).where(Envio.tracking_code == tracking_code))
            if actual is None:
                raise HTTPException(status_code=404, detail="Envío no encontrado")

            if actual.version != payload.version_esperada:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "version_conflict",
                        "message": "Conflicto de concurrencia: el envío fue modificado por otra operación",
                        "tracking_code": tracking_code,
                        "version_esperada": payload.version_esperada,
                        "version_actual": actual.version,
                        "estado_actual": actual.estado,
                    },
                )

            permitidos = TRANSICIONES_VALIDAS.get(actual.estado, set())
            if payload.nuevo_estado not in permitidos:
                raise HTTPException(
                    status_code=400,
                    detail=f"Transición no permitida: {actual.estado} -> {payload.nuevo_estado}",
                )

            nueva_ubicacion = payload.ultima_ubicacion or actual.ultima_ubicacion
            stmt = (
                update(Envio)
                .where(Envio.tracking_code == tracking_code, Envio.version == payload.version_esperada)
                .values(
                    estado=payload.nuevo_estado,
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
                        "version_esperada": payload.version_esperada,
                        "version_actual": refrescado.version if refrescado else None,
                        "estado_actual": refrescado.estado if refrescado else None,
                    },
                )

            nueva_version = payload.version_esperada + 1
            session.add(
                HistorialEstado(
                    envio_id=actual.id,
                    estado_anterior=actual.estado,
                    estado_nuevo=payload.nuevo_estado,
                    version_resultante=nueva_version,
                    actor_rol=payload.actor_rol,
                    observacion=payload.observacion or f"Transición a {payload.nuevo_estado}",
                    timestamp=ahora,
                )
            )
            session.commit()
            actualizado = session.scalar(select(Envio).where(Envio.tracking_code == tracking_code))
            assert actualizado is not None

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

    return application


app = create_app()

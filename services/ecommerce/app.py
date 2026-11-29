"""Servicio FastAPI parametrizable para nodos e-commerce (Módulos 2, 3 y 4)."""

import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
import os
from pathlib import Path
import socket
import uuid

from fastapi import FastAPI, HTTPException
import httpx
from pydantic import BaseModel, Field
import redis.asyncio as redis_async
from redis.exceptions import RedisError
from sqlalchemy import DateTime, Integer, Numeric, String, create_engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

logger = logging.getLogger("enviali.ecommerce")

SERVICE_VERSION = "0.4.0"

OPENAPI_TAGS = [
    {"name": "Health", "description": "Sondas de liveness, readiness y metadata del nodo tienda."},
    {"name": "Catálogo", "description": "Consulta de productos almacenados en SQLite aislado."},
    {"name": "Checkout", "description": "Cotización y alta síncrona vía discovery contra Central."},
    {"name": "Tracking", "description": "Réplica local SQLite sincronizada por Redis Pub/Sub."},
]


class Base(DeclarativeBase):
    """Base declarativa ORM para la base SQLite aislada de cada tienda."""


class Producto(Base):
    """Producto comercial almacenado localmente en la tienda."""

    __tablename__ = "productos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    precio: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    largo_cm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    ancho_cm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    alto_cm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    peso_kg: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    stock: Mapped[int] = mapped_column(Integer, nullable=False)


class OrdenLocal(Base):
    """Orden comercial confirmada localmente en el nodo e-commerce."""

    __tablename__ = "ordenes_locales"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comprador_email: Mapped[str] = mapped_column(String(120), nullable=False)
    direccion_destino: Mapped[str] = mapped_column(String(200), nullable=False)
    producto_sku: Mapped[str] = mapped_column(String(40), nullable=False)
    cantidad: Mapped[int] = mapped_column(Integer, nullable=False)
    zona_codigo: Mapped[int] = mapped_column(Integer, nullable=False)
    total_productos: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    costo_envio: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    tracking_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    estado_orden: Mapped[str] = mapped_column(String(32), nullable=False, default="CONFIRMADA")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TrackingReplica(Base):
    """Réplica local de tracking actualizada asíncronamente por Redis Pub/Sub."""

    __tablename__ = "tracking_replicas"

    tracking_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    orden_local_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estado_actual: Mapped[str] = mapped_column(String(32), nullable=False)
    version_central: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ultima_ubicacion: Mapped[str] = mapped_column(String(120), nullable=False)
    ultimo_event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ultimo_evento_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sincronizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


SEED_PRODUCTOS_POR_RUBRO: dict[
    str, tuple[tuple[str, str, Decimal, Decimal, Decimal, Decimal, Decimal, int], ...]
] = {
    "indumentaria": (
        (
            "IND-REM-001",
            "Remera Algodón Enviali",
            Decimal("18500.00"),
            Decimal("30.00"),
            Decimal("25.00"),
            Decimal("4.00"),
            Decimal("0.350"),
            25,
        ),
        (
            "IND-CAM-002",
            "Campera Urbana Impermeable",
            Decimal("64000.00"),
            Decimal("45.00"),
            Decimal("35.00"),
            Decimal("12.00"),
            Decimal("0.950"),
            12,
        ),
    ),
    "alimentos": (
        (
            "ALI-YER-001",
            "Yerba Mate Orgánica 1kg",
            Decimal("6200.00"),
            Decimal("22.00"),
            Decimal("14.00"),
            Decimal("9.00"),
            Decimal("1.050"),
            40,
        ),
        (
            "ALI-CAF-002",
            "Café Molido Especialidad 500g",
            Decimal("14900.00"),
            Decimal("18.00"),
            Decimal("11.00"),
            Decimal("8.00"),
            Decimal("0.550"),
            30,
        ),
    ),
}


class CheckoutRequest(BaseModel):
    """Solicitud de compra que dispara cotización y alta síncrona contra Central."""

    producto_sku: str = Field(min_length=2, max_length=40)
    cantidad: int = Field(default=1, ge=1, le=50)
    zona_codigo: int = Field(ge=1, le=3)
    comprador_email: str = Field(min_length=3, max_length=120)
    direccion_destino: str = Field(min_length=3, max_length=200)


class HealthLiveResponse(BaseModel):
    """Respuesta liviana de liveness sin consultar SQLite."""

    status: str
    service: str
    hostname: str


class HealthResponse(BaseModel):
    """Respuesta de salud y readiness con verificación real del SQLite local."""

    status: str
    service: str
    store_id: str
    store_name: str
    rubro: str
    hostname: str
    db_engine: str
    db_path: str
    productos_count: int
    replicas_count: int


class InfoResponse(BaseModel):
    """Metadata del nodo e-commerce y versión del contrato."""

    service: str
    store_id: str
    store_name: str
    rubro: str
    role: str
    execution_model: str
    hostname: str
    db_engine: str
    db_path: str
    network: str
    version: str = SERVICE_VERSION


class ProductoResponse(BaseModel):
    """Producto disponible en el catálogo local de la tienda."""

    sku: str
    nombre: str
    precio: float
    largo_cm: float
    ancho_cm: float
    alto_cm: float
    peso_kg: float
    stock: int


class CheckoutResponse(BaseModel):
    """Confirmación de orden local, tracking asignado y origen de discovery."""

    orden_id: int
    orden_externa_id: str
    store_id: str
    tracking_code: str
    otp_pin: str | None = None
    estado: str
    version: int
    total_productos: float
    costo_envio: float
    total_general: float
    discovery_source: str = "fallback_config"
    cotizacion: dict[str, object]


class OrdenLocalResponse(BaseModel):
    """Orden comercial persistida localmente en SQLite."""

    id: int
    comprador_email: str
    producto_sku: str
    cantidad: int
    zona_codigo: int
    total_productos: float
    costo_envio: float
    tracking_code: str
    estado_orden: str
    created_at: str


class TrackingReplicaResponse(BaseModel):
    """Estado replicado de un envío consultado desde SQLite local."""

    source: str
    store_id: str
    tracking_code: str
    orden_local_id: int | None = None
    estado_actual: str
    version_central: int
    ultima_ubicacion: str
    ultimo_event_id: str | None = None
    ultimo_evento_at: str | None = None
    sincronizado_at: str


def apply_tracking_event(session_factory: sessionmaker, store_id: str, event: dict[str, object]) -> bool:
    """Aplica un evento Pub/Sub en SQLite respetando filtro por tienda e idempotencia causal."""
    if event.get("tienda_id") != store_id:
        return False

    tracking_code = str(event.get("tracking_code", "")).strip()
    if not tracking_code:
        return False

    try:
        incoming_version = int(event.get("version", 0))
    except (TypeError, ValueError):
        return False
    if incoming_version <= 0:
        return False

    ahora = datetime.now(timezone.utc)
    estado = str(event.get("estado", "CREADO"))
    ubicacion = str(event.get("ultima_ubicacion", "Centro Logístico"))
    event_id = str(event.get("event_id", "")) or None
    evento_at = str(event.get("timestamp", "")) or None

    with session_factory() as session:
        replica = session.get(TrackingReplica, tracking_code)
        if replica is not None:
            if incoming_version <= replica.version_central:
                return False
            replica.estado_actual = estado
            replica.version_central = incoming_version
            replica.ultima_ubicacion = ubicacion
            replica.ultimo_event_id = event_id
            replica.ultimo_evento_at = evento_at
            replica.sincronizado_at = ahora
            session.commit()
            return True

        orden = session.scalar(select(OrdenLocal).where(OrdenLocal.tracking_code == tracking_code))
        session.add(
            TrackingReplica(
                tracking_code=tracking_code,
                orden_local_id=orden.id if orden else None,
                estado_actual=estado,
                version_central=incoming_version,
                ultima_ubicacion=ubicacion,
                ultimo_event_id=event_id,
                ultimo_evento_at=evento_at,
                sincronizado_at=ahora,
            )
        )
        session.commit()
        return True


def _serialize_replica(replica: TrackingReplica, store_id: str) -> dict[str, object]:
    return {
        "source": "sqlite_replica",
        "store_id": store_id,
        "tracking_code": replica.tracking_code,
        "orden_local_id": replica.orden_local_id,
        "estado_actual": replica.estado_actual,
        "version_central": replica.version_central,
        "ultima_ubicacion": replica.ultima_ubicacion,
        "ultimo_event_id": replica.ultimo_event_id,
        "ultimo_evento_at": replica.ultimo_evento_at,
        "sincronizado_at": replica.sincronizado_at.isoformat(),
    }


async def resolve_central_url(
    fallback_url: str,
    redis_url: str,
    discovery_enabled: bool = True,
    registry_client: object | None = None,
) -> tuple[str, str]:
    """Descubre una instancia activa de central en Redis Registry con fallback seguro."""
    if not discovery_enabled or (registry_client is None and not redis_url):
        return fallback_url, "fallback_config"

    owned_client = None
    client = registry_client
    try:
        if client is None:
            owned_client = redis_async.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
            )
            client = owned_client

        keys: list[str] = []
        async for key in client.scan_iter(match="enviali:registry:central:*"):
            keys.append(key)
        keys.sort()

        for key in keys:
            raw_value = await client.get(key)
            if not isinstance(raw_value, str):
                continue
            try:
                data = json.loads(raw_value)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get("status") == "ready" and isinstance(data.get("url"), str):
                discovered = data["url"].strip().rstrip("/")
                if discovered:
                    return discovered, "redis_registry"
    except (RedisError, OSError) as exc:
        logger.warning("Discovery client-side en Redis falló; usando fallback: %s", exc)
    finally:
        if owned_client is not None:
            with suppress(Exception):
                await owned_client.aclose()

    return fallback_url, "fallback_config"


def create_app(
    store_id: str | None = None,
    store_name: str | None = None,
    store_rubro: str | None = None,
    db_path: str | None = None,
    central_api_url: str | None = None,
    redis_url: str | None = None,
    redis_channel: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    enable_pubsub_worker: bool | None = None,
    enable_registry_heartbeat: bool | None = None,
    discovery_enabled: bool | None = None,
    registry_client: object | None = None,
) -> FastAPI:
    """Construye la aplicación FastAPI parametrizada para una tienda con SQLite aislado."""
    resolved_store_id = store_id or os.getenv("STORE_ID", "tienda-1")
    resolved_store_name = store_name or os.getenv("STORE_NAME", "Tienda 1 - Indumentaria")
    resolved_rubro = (store_rubro or os.getenv("STORE_RUBRO", "indumentaria")).lower()
    resolved_db_path = db_path or os.getenv("DB_PATH", "/data/tienda.db")
    resolved_central_url = (central_api_url or os.getenv("CENTRAL_API_URL", "http://central:8000")).rstrip("/")
    resolved_redis_url = redis_url if redis_url is not None else os.getenv("REDIS_URL", "").strip()
    resolved_channel = (
        redis_channel or os.getenv("REDIS_CHANNEL", "enviali:eventos:envios")
    ).strip() or "enviali:eventos:envios"
    run_worker = bool(resolved_redis_url) if enable_pubsub_worker is None else enable_pubsub_worker
    run_registry = bool(resolved_redis_url) if enable_registry_heartbeat is None else enable_registry_heartbeat
    use_discovery = (
        os.getenv("DISCOVERY_ENABLED", "true").strip().lower() in {"1", "true", "yes"}
        if discovery_enabled is None
        else discovery_enabled
    )
    ttl_seconds = max(int(os.getenv("REGISTRY_TTL_SECONDS", "15")), 3)
    heartbeat_seconds = max(int(os.getenv("REGISTRY_HEARTBEAT_SECONDS", "5")), 1)
    advertise_url = os.getenv("SERVICE_ADVERTISE_URL", f"http://{resolved_store_id}:8000").strip() or (
        f"http://{resolved_store_id}:8000"
    )

    db_url = "sqlite:///:memory:" if resolved_db_path == ":memory:" else f"sqlite:///{resolved_db_path}"
    engine = create_engine(
        db_url,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def _check_sqlite_ready() -> tuple[int, int]:
        with session_factory() as session:
            session.execute(text("SELECT 1"))
            productos_count = session.scalar(select(func.count()).select_from(Producto)) or 0
            replicas_count = session.scalar(select(func.count()).select_from(TrackingReplica)) or 0
        return productos_count, replicas_count

    async def _pubsub_loop() -> None:
        while True:
            client = redis_async.from_url(resolved_redis_url, decode_responses=True)
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            try:
                await pubsub.subscribe(resolved_channel)
                async for message in pubsub.listen():
                    raw_data = message.get("data")
                    if not isinstance(raw_data, str):
                        continue
                    try:
                        payload = json.loads(raw_data)
                    except ValueError:
                        continue
                    if isinstance(payload, dict):
                        await asyncio.to_thread(apply_tracking_event, session_factory, resolved_store_id, payload)
            except asyncio.CancelledError:
                raise
            except (RedisError, OSError) as exc:
                logger.warning("[%s] Reconectando Redis Pub/Sub: %s", resolved_store_id, exc)
                await asyncio.sleep(2.0)
            finally:
                with suppress(Exception):
                    await pubsub.unsubscribe(resolved_channel)
                    await pubsub.aclose()
                    await client.aclose()

    async def _registry_loop(instance_id: str, reg_key: str) -> None:
        registered_at = datetime.now(timezone.utc).isoformat()
        while True:
            client = None
            try:
                try:
                    await asyncio.to_thread(_check_sqlite_ready)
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
                        "service": resolved_store_id,
                        "instance_id": instance_id,
                        "url": advertise_url,
                        "gateway_path": f"/{resolved_store_id}",
                        "docs_url": f"/{resolved_store_id}/docs",
                        "status": "ready",
                        "version": SERVICE_VERSION,
                        "metadata": {"rubro": resolved_rubro, "store_name": resolved_store_name},
                        "registered_at": registered_at,
                        "last_heartbeat": datetime.now(timezone.utc).isoformat(),
                    }
                    await client.set(reg_key, json.dumps(payload), ex=ttl_seconds)
                else:
                    await client.delete(reg_key)
            except asyncio.CancelledError:
                raise
            except (RedisError, OSError) as exc:
                logger.warning("[%s] Heartbeat Service Registry omitido: %s", resolved_store_id, exc)
            finally:
                if client is not None:
                    with suppress(Exception):
                        await client.aclose()
            await asyncio.sleep(heartbeat_seconds)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        if resolved_db_path != ":memory:":
            Path(resolved_db_path).parent.mkdir(parents=True, exist_ok=True)
        Base.metadata.create_all(bind=engine)
        seed_rows = SEED_PRODUCTOS_POR_RUBRO.get(resolved_rubro, ())
        if seed_rows:
            with session_factory() as session:
                existentes = set(session.scalars(select(Producto.sku)))
                faltantes = [
                    Producto(
                        sku=sku,
                        nombre=nombre,
                        precio=precio,
                        largo_cm=largo,
                        ancho_cm=ancho,
                        alto_cm=alto,
                        peso_kg=peso,
                        stock=stock,
                    )
                    for sku, nombre, precio, largo, ancho, alto, peso, stock in seed_rows
                    if sku not in existentes
                ]
                if faltantes:
                    session.add_all(faltantes)
                    session.commit()

        managed_client: httpx.AsyncClient | None = None
        if http_client is not None:
            app_instance.state.http_client = http_client
        else:
            managed_client = httpx.AsyncClient(timeout=5.0)
            app_instance.state.http_client = managed_client

        worker_task: asyncio.Task[None] | None = None
        if run_worker and resolved_redis_url:
            worker_task = asyncio.create_task(_pubsub_loop())

        instance_id = socket.gethostname()
        reg_key = f"enviali:registry:{resolved_store_id}:{instance_id}"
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
            if worker_task is not None:
                worker_task.cancel()
                with suppress(asyncio.CancelledError):
                    await worker_task
            if managed_client is not None:
                await managed_client.aclose()
            engine.dispose()

    application = FastAPI(
        title="Enviali - Nodo E-commerce",
        description=f"API REST parametrizada para nodo e-commerce ({resolved_store_name}).",
        version=SERVICE_VERSION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.session_factory = session_factory

    @application.get("/health/live", response_model=HealthLiveResponse, tags=["Health"])
    def health_live() -> dict[str, str]:
        """Verifica que el proceso HTTP esté vivo sin consultar SQLite."""
        return {
            "status": "alive",
            "service": resolved_store_id,
            "hostname": socket.gethostname(),
        }

    @application.get("/health/ready", response_model=HealthResponse, tags=["Health"])
    def health_ready() -> dict[str, str | int]:
        """Verifica conectividad real contra el SQLite local para recibir tráfico."""
        try:
            productos_count, replicas_count = _check_sqlite_ready()
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=503, detail="database unavailable") from exc

        return {
            "status": "ready",
            "service": resolved_store_id,
            "store_id": resolved_store_id,
            "store_name": resolved_store_name,
            "rubro": resolved_rubro,
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "db_path": resolved_db_path,
            "productos_count": productos_count,
            "replicas_count": replicas_count,
        }

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    def health() -> dict[str, str | int]:
        """Verifica conectividad real contra el SQLite local de la tienda."""
        try:
            productos_count, replicas_count = _check_sqlite_ready()
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=503, detail="database unavailable") from exc

        return {
            "status": "ok",
            "service": resolved_store_id,
            "store_id": resolved_store_id,
            "store_name": resolved_store_name,
            "rubro": resolved_rubro,
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "db_path": resolved_db_path,
            "productos_count": productos_count,
            "replicas_count": replicas_count,
        }

    @application.get("/info", response_model=InfoResponse, tags=["Health"])
    def info() -> dict[str, str]:
        """Expone metadata del nodo e-commerce y su modelo de ejecución."""
        return {
            "service": resolved_store_id,
            "store_id": resolved_store_id,
            "store_name": resolved_store_name,
            "rubro": resolved_rubro,
            "role": "Nodo E-commerce Autónomo",
            "execution_model": "microservicios",
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "db_path": resolved_db_path,
            "network": "enviali-net",
            "version": SERVICE_VERSION,
        }

    @application.get("/productos", response_model=list[ProductoResponse], tags=["Catálogo"])
    def listar_productos() -> list[dict[str, object]]:
        """Lista los productos almacenados en el SQLite local de la tienda."""
        with session_factory() as session:
            rows = session.scalars(select(Producto).order_by(Producto.id.asc())).all()
            return [
                {
                    "sku": p.sku,
                    "nombre": p.nombre,
                    "precio": float(p.precio),
                    "largo_cm": float(p.largo_cm),
                    "ancho_cm": float(p.ancho_cm),
                    "alto_cm": float(p.alto_cm),
                    "peso_kg": float(p.peso_kg),
                    "stock": p.stock,
                }
                for p in rows
            ]

    @application.post(
        "/checkout",
        status_code=201,
        response_model=CheckoutResponse,
        responses={
            400: {"description": "Stock insuficiente"},
            404: {"description": "Producto no encontrado"},
            503: {"description": "Nodo Central no disponible"},
        },
        tags=["Checkout"],
    )
    async def realizar_checkout(payload: CheckoutRequest) -> dict[str, object]:
        """Cotiza y registra envío síncronamente contra Central y guarda la orden local."""
        with session_factory() as session:
            producto = session.scalar(select(Producto).where(Producto.sku == payload.producto_sku))
            if producto is None:
                raise HTTPException(status_code=404, detail=f"Producto no encontrado: {payload.producto_sku}")
            if producto.stock < payload.cantidad:
                raise HTTPException(status_code=400, detail="Stock insuficiente para el checkout")

            largo = float(producto.largo_cm)
            ancho = float(producto.ancho_cm)
            alto = float(producto.alto_cm) * payload.cantidad
            peso_total = float(producto.peso_kg * payload.cantidad)
            total_productos = (producto.precio * payload.cantidad).quantize(Decimal("0.01"))

        target_central_url, discovery_source = await resolve_central_url(
            resolved_central_url,
            resolved_redis_url,
            discovery_enabled=use_discovery,
            registry_client=registry_client,
        )
        client: httpx.AsyncClient = application.state.http_client
        orden_externa_id = f"{resolved_store_id}-{uuid.uuid4().hex[:8].upper()}"

        try:
            cot_resp = await client.post(
                f"{target_central_url}/api/v1/cotizar",
                json={
                    "largo_cm": largo,
                    "ancho_cm": ancho,
                    "alto_cm": alto,
                    "peso_real_kg": peso_total,
                    "zona_codigo": payload.zona_codigo,
                },
            )
            if cot_resp.status_code != 200:
                raise HTTPException(
                    status_code=503,
                    detail=f"Central devolvió HTTP {cot_resp.status_code} al cotizar",
                )
            cotizacion = cot_resp.json()

            env_resp = await client.post(
                f"{target_central_url}/api/v1/envios",
                json={
                    "tienda_id": resolved_store_id,
                    "orden_externa_id": orden_externa_id,
                    "zona_codigo": payload.zona_codigo,
                    "largo_cm": largo,
                    "ancho_cm": ancho,
                    "alto_cm": alto,
                    "peso_real_kg": peso_total,
                    "ultima_ubicacion": f"Depósito {resolved_store_name}",
                },
            )
            if env_resp.status_code != 201:
                raise HTTPException(
                    status_code=503,
                    detail=f"Central devolvió HTTP {env_resp.status_code} al registrar envío",
                )
            envio = env_resp.json()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Nodo Central no disponible durante checkout síncrono ({type(exc).__name__})",
            ) from exc

        ahora = datetime.now(timezone.utc)
        costo_envio = Decimal(str(envio["costo_total"]))
        tracking_code = str(envio["tracking_code"])

        with session_factory() as session:
            producto_db = session.scalar(select(Producto).where(Producto.sku == payload.producto_sku))
            if producto_db is not None and producto_db.stock >= payload.cantidad:
                producto_db.stock -= payload.cantidad
            orden = OrdenLocal(
                comprador_email=payload.comprador_email,
                direccion_destino=payload.direccion_destino,
                producto_sku=payload.producto_sku,
                cantidad=payload.cantidad,
                zona_codigo=payload.zona_codigo,
                total_productos=total_productos,
                costo_envio=costo_envio,
                tracking_code=tracking_code,
                estado_orden="CONFIRMADA",
                created_at=ahora,
            )
            session.add(orden)
            session.flush()
            existing_replica = session.get(TrackingReplica, tracking_code)
            if existing_replica is None:
                session.add(
                    TrackingReplica(
                        tracking_code=tracking_code,
                        orden_local_id=orden.id,
                        estado_actual=str(envio["estado"]),
                        version_central=int(envio["version"]),
                        ultima_ubicacion=str(envio["ultima_ubicacion"]),
                        ultimo_event_id=None,
                        ultimo_evento_at=str(envio.get("updated_at", ahora.isoformat())),
                        sincronizado_at=ahora,
                    )
                )
            elif existing_replica.orden_local_id is None:
                existing_replica.orden_local_id = orden.id
            session.commit()
            orden_id = orden.id

        return {
            "orden_id": orden_id,
            "orden_externa_id": orden_externa_id,
            "store_id": resolved_store_id,
            "tracking_code": tracking_code,
            "otp_pin": envio.get("otp_pin"),
            "estado": envio["estado"],
            "version": envio["version"],
            "total_productos": float(total_productos),
            "costo_envio": float(costo_envio),
            "total_general": float(total_productos + costo_envio),
            "discovery_source": discovery_source,
            "cotizacion": cotizacion,
        }

    @application.get("/ordenes", response_model=list[OrdenLocalResponse], tags=["Checkout"])
    def listar_ordenes() -> list[dict[str, object]]:
        """Lista las órdenes comerciales guardadas en el SQLite local."""
        with session_factory() as session:
            rows = session.scalars(select(OrdenLocal).order_by(OrdenLocal.id.desc()).limit(50)).all()
            return [
                {
                    "id": o.id,
                    "comprador_email": o.comprador_email,
                    "producto_sku": o.producto_sku,
                    "cantidad": o.cantidad,
                    "zona_codigo": o.zona_codigo,
                    "total_productos": float(o.total_productos),
                    "costo_envio": float(o.costo_envio),
                    "tracking_code": o.tracking_code,
                    "estado_orden": o.estado_orden,
                    "created_at": o.created_at.isoformat(),
                }
                for o in rows
            ]

    @application.get("/replicas", response_model=list[TrackingReplicaResponse], tags=["Tracking"])
    def listar_replicas() -> list[dict[str, object]]:
        """Lista todas las réplicas de tracking sincronizadas en SQLite local."""
        with session_factory() as session:
            rows = session.scalars(select(TrackingReplica).order_by(TrackingReplica.sincronizado_at.desc())).all()
            return [_serialize_replica(r, resolved_store_id) for r in rows]

    @application.get(
        "/replica/tracking/{tracking_code}",
        response_model=TrackingReplicaResponse,
        responses={404: {"description": "Tracking no encontrado en réplica local"}},
        tags=["Tracking"],
    )
    def consultar_tracking_local(tracking_code: str) -> dict[str, object]:
        """Consulta el tracking exclusivamente desde la réplica SQLite local."""
        with session_factory() as session:
            replica = session.get(TrackingReplica, tracking_code)
            if replica is None:
                raise HTTPException(status_code=404, detail="Tracking no encontrado en réplica local")
            return _serialize_replica(replica, resolved_store_id)

    return application


app = create_app()

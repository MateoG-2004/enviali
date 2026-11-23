"""Servicio FastAPI parametrizable para nodos e-commerce (Módulo 2 — Infraestructura)."""

from contextlib import asynccontextmanager
from decimal import Decimal
import os
from pathlib import Path
import socket

from fastapi import FastAPI, HTTPException
from sqlalchemy import Integer, Numeric, String, create_engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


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


def create_app(
    store_id: str | None = None,
    store_name: str | None = None,
    store_rubro: str | None = None,
    db_path: str | None = None,
) -> FastAPI:
    """Construye la aplicación FastAPI parametrizada para una tienda con SQLite aislado."""
    resolved_store_id = store_id or os.getenv("STORE_ID", "tienda-1")
    resolved_store_name = store_name or os.getenv("STORE_NAME", "Tienda 1 - Indumentaria")
    resolved_rubro = (store_rubro or os.getenv("STORE_RUBRO", "indumentaria")).lower()
    resolved_db_path = db_path or os.getenv("DB_PATH", "/data/tienda.db")

    db_url = "sqlite:///:memory:" if resolved_db_path == ":memory:" else f"sqlite:///{resolved_db_path}"
    engine = create_engine(db_url, pool_pre_ping=True, connect_args={"check_same_thread": False})
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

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
        yield
        engine.dispose()

    application = FastAPI(title=f"Enviali - {resolved_store_name}", version="0.2.0", lifespan=lifespan)
    application.state.engine = engine

    @application.get("/health")
    def health() -> dict[str, str | int]:
        """Verifica conectividad real contra el SQLite local de la tienda."""
        try:
            with session_factory() as session:
                session.execute(text("SELECT 1"))
                productos_count = session.scalar(select(func.count()).select_from(Producto)) or 0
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
        }

    @application.get("/info")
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
        }

    return application


app = create_app()

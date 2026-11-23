"""Servicio FastAPI del Nodo Central de Enviali (Módulo 2 — Infraestructura)."""

from contextlib import asynccontextmanager
from decimal import Decimal
import os
import socket

from fastapi import FastAPI, HTTPException
from sqlalchemy import Integer, Numeric, String, create_engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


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


SEED_TARIFAS: tuple[tuple[int, str, Decimal, Decimal, Decimal], ...] = (
    (1, "Córdoba Capital", Decimal("2500.00"), Decimal("1.00"), Decimal("800.00")),
    (2, "Interior / Gran Córdoba", Decimal("3500.00"), Decimal("1.25"), Decimal("1000.00")),
    (3, "Nacional", Decimal("5000.00"), Decimal("1.60"), Decimal("1300.00")),
)


def create_app(database_url: str | None = None) -> FastAPI:
    """Construye la aplicación FastAPI del Nodo Central conectada a su BD aislada."""
    url = database_url or os.getenv("DATABASE_URL", "sqlite:///./central_local.db")
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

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
        yield
        engine.dispose()

    application = FastAPI(title="Enviali - Nodo Central", version="0.2.0", lifespan=lifespan)
    application.state.engine = engine

    @application.get("/health")
    def health() -> dict[str, str | int]:
        """Verifica conectividad real contra la BD y devuelve metadata del nodo."""
        try:
            with session_factory() as session:
                session.execute(text("SELECT 1"))
                tarifas_count = session.scalar(select(func.count()).select_from(TarifaZona)) or 0
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=503, detail="database unavailable") from exc

        return {
            "status": "ok",
            "service": "central",
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "tarifas_count": tarifas_count,
        }

    @application.get("/info")
    def info() -> dict[str, str]:
        """Expone información básica del nodo y su modelo de ejecución."""
        return {
            "service": "central",
            "role": "Nodo Central Enviali",
            "execution_model": "microservicios",
            "hostname": socket.gethostname(),
            "db_engine": engine.dialect.name,
            "network": "enviali-net",
        }

    return application


app = create_app()

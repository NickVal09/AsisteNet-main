from datetime import datetime

from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class CorreccionHoras(Base):
    """Auditoría de una corrección masiva de horas sobre marcaciones.

    Cada ejecución guarda el detalle original de las filas modificadas para
    poder revertirla sin depender de archivos externos.
    """

    __tablename__ = "correcciones_horas"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    fecha_desde = Column(DateTime, nullable=False)
    fecha_hasta = Column(DateTime, nullable=True)
    horas = Column(Integer, nullable=False)
    cantidad = Column(Integer, nullable=False, default=0)
    estado = Column(String(20), nullable=False, default="aplicada")  # aplicada | revertida
    mensaje = Column(String(255), nullable=True)
    creado_el = Column(DateTime, default=datetime.utcnow, nullable=False)
    revertido_el = Column(DateTime, nullable=True)

    detalles = relationship(
        "CorreccionHorasDetalle",
        back_populates="correccion",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class CorreccionHorasDetalle(Base):
    """Respaldo por marcación corregida (permite reversión exacta)."""

    __tablename__ = "correcciones_horas_detalle"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    correccion_id = Column(
        Integer,
        ForeignKey("correcciones_horas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    marcacion_id = Column(BigInteger, nullable=False, index=True)
    user_id = Column(String(50), nullable=True)
    timestamp_original = Column(DateTime, nullable=False)
    timestamp_corregido = Column(DateTime, nullable=False)
    hash_deduplicacion = Column(String(64), nullable=True)

    correccion = relationship("CorreccionHoras", back_populates="detalles")

"""
Zona horaria oficial del sistema.

El reloj K20 y la base de datos guardan las **marcaciones** como hora local de
Perú (naive). Los campos de control (última conexión, inicio/fin de
sincronización) se guardan en UTC y se convierten al serializar (ver
`app.schemas.common.UTCDateTime`).

`zoneinfo` necesita la base de datos IANA: en la imagen `python:*-slim` se
instala con el paquete `tzdata` de `requirements.txt`.
"""

from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

ZONA_HORARIA = ZoneInfo("America/Lima")

# Pequeña holgura para no descartar marcas recién hechas si el reloj del K20
# está unos minutos adelantado respecto al servidor. No oculta relojes con
# horas, días o años de desfase.
TOLERANCIA_FUTURO = timedelta(minutes=5)


def ahora_local() -> datetime:
    """Hora actual de Perú como datetime naive (mismo formato que las marcaciones)."""
    return datetime.now(ZONA_HORARIA).replace(tzinfo=None)


def normalizar_local(valor: Optional[datetime]) -> Optional[datetime]:
    """
    Convierte un datetime a hora local de Perú sin zona horaria (naive).

    - Si ya es naive se asume que está en hora local de Perú (igual que MySQL).
    - Si trae zona horaria (por ejemplo un filtro enviado como `-05:00` o
      `+00:00`) se convierte a America/Lima antes de compararlo con la BD.
    """
    if valor is None:
        return None
    if valor.tzinfo is None:
        return valor
    return valor.astimezone(ZONA_HORARIA).replace(tzinfo=None)


def limite_futuro(referencia: Optional[datetime] = None) -> datetime:
    """Último instante (hora Perú) que aún se considera válido, con holgura."""
    ref_local = normalizar_local(referencia) if referencia is not None else ahora_local()
    return ref_local + TOLERANCIA_FUTURO


def es_fecha_futura(
    ts: Optional[datetime],
    referencia: Optional[datetime] = None,
) -> bool:
    """
    Indica si una marca es posterior al momento actual de Perú (+ holgura).

    Se compara el instante completo (no solo el año): así también se detectan
    relojes desconfigurados que generan fechas futuras dentro del mismo año.
    """
    if ts is None:
        return False
    ts_local = normalizar_local(ts)
    return ts_local > limite_futuro(referencia)


def motivo_fecha_futura(
    ts: Optional[datetime],
    referencia: Optional[datetime] = None,
) -> Optional[str]:
    """Motivo auditable para una marcación futura (o None si la fecha es válida)."""
    if not es_fecha_futura(ts, referencia):
        return None
    ts_local = normalizar_local(ts)
    ref_local = normalizar_local(referencia) if referencia is not None else ahora_local()
    if ts_local.year > ref_local.year:
        return f"fecha_futura_anio_{ts_local.year}"
    return "fecha_futura"

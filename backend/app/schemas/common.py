"""
Tipos compartidos de serialización.

En la base de datos conviven dos tipos de fechas:

1. Campos de control (última conexión con el K20, inicio/fin de una
   sincronización, último error): se guardan en **UTC** con
   `datetime.utcnow()` y se serializan con el sufijo `+00:00` (`UTCDateTime`).
   Si se enviaran sin zona, JavaScript los interpretaría como hora local y en
   Perú (UTC-5) se verían 5 horas adelantados.

2. Marcaciones y horas de registro: se guardan en **hora local de Perú**
   (naive, igual que el reloj K20). Se serializan con el offset `-05:00`
   (`LocalDateTime`) para que cualquier cliente (navegador, Excel, integración)
   los interprete como el mismo instante sin depender de la zona del equipo.
"""

from datetime import datetime, timezone
from typing import Annotated, Optional

from pydantic import PlainSerializer

from app.core.timezone import ZONA_HORARIA


def utc_iso(valor: Optional[datetime]) -> Optional[str]:
    """Convierte un datetime naive guardado en UTC a ISO-8601 con zona."""
    if valor is None:
        return None
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=timezone.utc)
    return valor.isoformat()


def local_iso(valor: Optional[datetime]) -> Optional[str]:
    """Convierte un datetime naive en hora de Perú a ISO-8601 con offset -05:00."""
    if valor is None:
        return None
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=ZONA_HORARIA)
    else:
        valor = valor.astimezone(ZONA_HORARIA)
    return valor.isoformat()


# datetime almacenado en UTC -> "2026-11-19T14:41:00+00:00"
UTCDateTime = Annotated[
    datetime,
    PlainSerializer(utc_iso, return_type=str, when_used="json"),
]

# datetime almacenado en hora local de Perú -> "2026-11-19T09:41:00-05:00"
LocalDateTime = Annotated[
    datetime,
    PlainSerializer(local_iso, return_type=str, when_used="json"),
]

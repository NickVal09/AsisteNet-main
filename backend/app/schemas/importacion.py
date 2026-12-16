from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict

from app.schemas.common import UTCDateTime


class ImportacionResult(BaseModel):
    ejecucion_id: int
    estado: str
    total_leidos: int
    nuevos_registros: int
    duplicados_omitidos: int
    fechas_sospechosas_detectadas: int
    trabajadores_actualizados: int
    errores: int
    mensaje_detalle: Optional[str] = None
    tiempo_segundos: float


class ImportacionColaboradoresResult(BaseModel):
    ejecucion_id: int
    estado: str
    archivo: str
    total_procesados: int
    trabajadores_creados: int
    trabajadores_actualizados: int
    trabajadores_omitidos: int
    nombres_no_disponibles: int = 0
    codigos_sin_coincidencia: int
    errores: int
    diferencias_detectadas_count: int
    mensaje_detalle: Optional[str] = None
    tiempo_segundos: float


class ImportacionExcelResult(BaseModel):
    ejecucion_id: int
    estado: str
    archivo: str
    hojas_procesadas: List[str]
    total_leidos: int
    nuevos_registros: int
    duplicados_omitidos: int
    fechas_sospechosas_detectadas: int
    trabajadores_creados: int
    trabajadores_actualizados: int
    trabajadores_omitidos: int = 0
    errores: int
    mensaje_detalle: Optional[str] = None
    tiempo_segundos: float


class EjecucionRead(BaseModel):
    id: int
    origen: str
    dispositivo_id: Optional[int] = None
    archivo_nombre: Optional[str] = None
    estado: str
    total_leidos: int
    nuevos_registros: int
    duplicados_omitidos: int
    fechas_sospechosas_detectadas: int
    errores: int
    mensaje_detalle: Optional[str] = None
    iniciado_el: UTCDateTime
    finalizado_el: Optional[UTCDateTime] = None

    model_config = ConfigDict(from_attributes=True)


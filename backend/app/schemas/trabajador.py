from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict

from app.schemas.common import LocalDateTime, UTCDateTime


class TrabajadorBase(BaseModel):
    user_id: str
    nombre: Optional[str] = None
    departamento: Optional[str] = None
    activo: bool = True


class TrabajadorRead(TrabajadorBase):
    id: int
    total_marcaciones: int
    primer_registro: Optional[LocalDateTime] = None
    ultimo_registro: Optional[LocalDateTime] = None
    created_at: UTCDateTime
    updated_at: UTCDateTime

    model_config = ConfigDict(from_attributes=True)


class PaginatedTrabajadores(BaseModel):
    items: List[TrabajadorRead]
    total: int
    page: int
    per_page: int
    total_pages: int


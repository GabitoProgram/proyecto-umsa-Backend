from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict

class AsignacionAulaIn(BaseModel):
    id_inscripcion: int
    id_examen: int
    id_aula: int


class AsignacionManualIn(AsignacionAulaIn):
    id_asiento: int


class AsignacionOut(BaseModel):
    id_asignacion: int
    id_inscripcion: int
    id_examen: int
    id_aula: int
    id_asiento: int
    numero_asiento: int
    nombre_aula: str
    nombre_bloque: Optional[str] = None
    nombre_piso: Optional[str] = None
    fecha_asignacion: datetime
    fecha_sorteo_asiento: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)

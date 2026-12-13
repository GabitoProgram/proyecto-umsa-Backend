from datetime import datetime, date
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

class PostulanteBase(BaseModel):
    ci: str
    nombres: str
    paterno: str = ""
    materno: str = ""
    genero: Optional[str] = None
    telefono: Optional[str] = None
    correo: Optional[str] = None
    direccion: Optional[str] = None
    fecha_nacimiento: Optional[date] = None

class PostulanteCreate(PostulanteBase):
    @model_validator(mode="after")
    def validar_apellidos(self):
        if not (self.paterno.strip() or self.materno.strip()):
            raise ValueError("Indique al menos un apellido (paterno o materno)")
        return self


class PostulanteUpdate(BaseModel):
    nombres: Optional[str] = None
    paterno: Optional[str] = None
    materno: Optional[str] = None
    model_config = ConfigDict(extra="forbid")
    genero: Optional[str] = None
    telefono: Optional[str] = None
    correo: Optional[str] = None
    direccion: Optional[str] = None
    fecha_nacimiento: Optional[date] = None

class PostulanteResponse(BaseModel):
    id_postulante: int
    ci: str
    nombres: str
    apellidos: str
    paterno: str
    materno: str
    genero: Optional[str] = None
    telefono: Optional[str] = None
    correo: Optional[str] = None
    direccion: Optional[str] = None
    fecha_nacimiento: Optional[date] = None
    estado_biometria: Optional[str] = "PENDIENTE"
    origen_registro: Optional[str] = "MANUAL"
    fecha_registro: Optional[datetime] = None
    # tiene_rostro: existe y está habilitado (aprobado por un administrador)
    tiene_rostro: bool = False
    # rostro_registrado: existe un registro facial aunque aún no esté habilitado
    rostro_registrado: bool = False
    id_rostro: Optional[int] = None
    cantidad_huellas: int = 0
    # Gestiones donde el postulante tiene al menos una inscripción, de la más
    # reciente a la más antigua y sin repetir.
    gestiones: List[str] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

PostulanteOut = PostulanteResponse

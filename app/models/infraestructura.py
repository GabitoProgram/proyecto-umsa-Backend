from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey,
    UniqueConstraint, CheckConstraint,
)
from sqlalchemy.orm import relationship
from app.core.database import Base

class Bloque(Base):
    __tablename__ = "bloques"

    id_bloque = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(100), unique=True, nullable=False)
    direccion = Column(String(200), nullable=True)
    referencia = Column(String(200), nullable=True)
    activo = Column(Boolean, default=True, nullable=False)
    fecha_registro = Column(DateTime, default=datetime.utcnow, nullable=False)

    pisos = relationship(
        "Piso",
        back_populates="bloque",
        cascade="all, delete-orphan",
        order_by="Piso.numero",
    )

class Piso(Base):
    __tablename__ = "pisos"
    __table_args__ = (
        UniqueConstraint("id_bloque", "numero", name="uq_pisos_bloque_numero"),
        CheckConstraint("numero >= -2", name="pisos_numero_check"),
    )

    id_piso = Column(Integer, primary_key=True, index=True)
    id_bloque = Column(
        Integer, ForeignKey("bloques.id_bloque", ondelete="RESTRICT"), nullable=False
    )
    numero = Column(Integer, nullable=False)
    nombre = Column(String(50), nullable=True)
    descripcion = Column(String(200), nullable=True)
    activo = Column(Boolean, default=True, nullable=False)

    bloque = relationship("Bloque", back_populates="pisos")
    aulas = relationship("Aula", back_populates="piso", order_by="Aula.nombre")

class Aula(Base):
    __tablename__ = "aulas"
    __table_args__ = (
        CheckConstraint('capacidad > 0', name='aulas_capacidad_check'),
        UniqueConstraint("id_piso", "nombre", name="uq_aulas_piso_nombre"),
    )

    id_aula = Column(Integer, primary_key=True, index=True)
    id_piso = Column(
        Integer, ForeignKey("pisos.id_piso", ondelete="RESTRICT"), nullable=True
    )
    nombre = Column(String(100), nullable=False)
    ubicacion = Column(String(150), nullable=True)
    capacidad = Column(Integer, nullable=False)
    activa = Column(Boolean, default=True, nullable=False)

    piso = relationship("Piso", back_populates="aulas")
    asientos = relationship("Asiento", back_populates="aula", cascade="all, delete-orphan")
    asignaciones = relationship(
        "Asignacion",
        back_populates="aula",
        primaryjoin="Aula.id_aula == foreign(Asignacion.id_aula)"
    )

class Asiento(Base):
    __tablename__ = "asientos"
    __table_args__ = (
        CheckConstraint('numero_asiento > 0', name='asientos_numero_asiento_check'),
        UniqueConstraint('id_aula', 'numero_asiento', name='uq_aula_numero_asiento'),
        UniqueConstraint('id_aula', 'id_asiento', name='uq_aula_asiento_compuesto'),
    )

    id_asiento = Column(Integer, primary_key=True, index=True)
    id_aula = Column(Integer, ForeignKey("aulas.id_aula", ondelete="CASCADE"), nullable=False)
    numero_asiento = Column(Integer, nullable=False)
    fila = Column(String(10), nullable=True)
    columna = Column(Integer, nullable=True)
    habilitado = Column(Boolean, default=True, nullable=False)

    aula = relationship("Aula", back_populates="asientos")
    asignaciones = relationship(
        "Asignacion",
        back_populates="asiento",
        primaryjoin="Asiento.id_asiento == foreign(Asignacion.id_asiento)"
    )

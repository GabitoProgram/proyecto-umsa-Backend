from datetime import date, time
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from app.core.database import get_db
from app.api.deps import get_current_user, require_super_admin, registrar_auditoria
from app.models.usuario import Usuario, RolUsuario
from app.models.auditoria import Auditoria
from app.models.academico import Carrera, Gestion, Examen, Inscripcion, PeriodoGestion
from app.models.asignacion import Asignacion
from app.models.marcacion import RegistroIngreso
from app.models.infraestructura import Bloque, Piso, Aula, Asiento
from app.schemas.base import (
    CarreraCreate, CarreraOut,
    GestionCreate, GestionOut,
    BloqueCreate, BloqueOut,
    PisoCreate, PisoOut,
    AulaCreate, AulaOut, AsientoOut,
    ExamenCreate,
    UsuarioCreate, UsuarioOut
)
from app.core.security import get_password_hash


class UsuarioUpdate(BaseModel):
    nombre_completo: str | None = None
    genero: str | None = None
    rol: RolUsuario | None = None
    activo: bool | None = None
    password: str | None = None


class AulaUpdate(BaseModel):
    nombre: str | None = None
    id_piso: int | None = None
    ubicacion: str | None = None
    capacidad: int | None = None
    activa: bool | None = None


class BloqueUpdate(BaseModel):
    nombre: str | None = None
    direccion: str | None = None
    referencia: str | None = None
    activo: bool | None = None


class PisoUpdate(BaseModel):
    id_bloque: int | None = None
    numero: int | None = None
    nombre: str | None = None
    descripcion: str | None = None
    activo: bool | None = None


class AsientoUpdate(BaseModel):
    numero_asiento: int | None = None
    fila: str | None = None
    columna: int | None = None
    habilitado: bool | None = None


class AsientosCreate(BaseModel):
    cantidad: int = Field(ge=1, le=1000)
    numero_inicial: int = Field(default=1, ge=1)


class CarreraUpdate(BaseModel):
    nombre: str | None = None
    codigo: str | None = None
    activa: bool | None = None


class GestionUpdate(BaseModel):
    nombre: str | None = None
    anio: int | None = None
    periodo: PeriodoGestion | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    estado: str | None = None


class ExamenUpdate(BaseModel):
    id_carrera: int | None = None
    id_gestion: int | None = None
    materia: str | None = None
    fecha: date | None = None
    hora_inicio: time | None = None
    hora_fin: time | None = None
    estado: str | None = None
    tolerancia_minutos: int | None = Field(default=None, ge=0, le=180)


class ExamenOut(BaseModel):
    id_examen: int
    id_carrera: int
    id_gestion: int
    materia: str
    fecha: date
    hora_inicio: time
    hora_fin: time
    estado: str
    tolerancia_minutos: int
    model_config = ConfigDict(from_attributes=True)


class AulaDetalleOut(BaseModel):
    id_aula: int
    nombre: str
    id_piso: int | None = None
    piso_numero: int | None = None
    piso_nombre: str | None = None
    id_bloque: int | None = None
    bloque_nombre: str | None = None
    bloque_direccion: str | None = None
    ubicacion: str | None = None
    ubicacion_completa: str | None = None
    capacidad: int
    activa: bool
    total_asientos: int = 0
    asientos_habilitados: int = 0

router = APIRouter(prefix="/admin", tags=["Administración"])

# USUARIOS
@router.post("/usuarios", response_model=UsuarioOut)
def crear_usuario(
    payload: UsuarioCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    if db.query(Usuario).filter(Usuario.usuario == payload.usuario).first():
        raise HTTPException(status_code=400, detail="El usuario ya existe")
    
    nuevo_usuario = Usuario(
        nombre_completo=payload.nombre_completo,
        genero=payload.genero,
        usuario=payload.usuario,
        password_hash=get_password_hash(payload.password),
        rol=payload.rol,
        activo=payload.activo
    )
    db.add(nuevo_usuario)
    db.commit()
    db.refresh(nuevo_usuario)
    registrar_auditoria(db, admin.id_usuario, "CREAR_USUARIO", "usuarios", f"Usuario {nuevo_usuario.usuario}")
    return nuevo_usuario


@router.get("/usuarios", response_model=List[UsuarioOut])
def listar_usuarios(
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_super_admin)
):
    return db.query(Usuario).order_by(Usuario.usuario).all()


@router.patch("/usuarios/{id_usuario}", response_model=UsuarioOut)
def actualizar_usuario(
    id_usuario: int,
    payload: UsuarioUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    usuario = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    cambios = payload.model_dump(exclude_unset=True)
    password = cambios.pop("password", None)
    if password:
        cambios["password_hash"] = get_password_hash(password)
    for campo, valor in cambios.items():
        setattr(usuario, campo, valor)
    db.commit()
    db.refresh(usuario)
    registrar_auditoria(db, admin.id_usuario, "ACTUALIZAR_USUARIO", "usuarios", f"Usuario {usuario.usuario}")
    return usuario

# CARRERAS
@router.post("/carreras", response_model=CarreraOut)
def crear_carrera(payload: CarreraCreate, db: Session = Depends(get_db), admin: Usuario = Depends(get_current_user)):
    carrera = Carrera(**payload.model_dump())
    db.add(carrera)
    db.commit()
    db.refresh(carrera)
    registrar_auditoria(db, admin.id_usuario, "CREAR_CARRERA", "carreras", f"Carrera {carrera.nombre}")
    return carrera

@router.get("/carreras", response_model=List[CarreraOut])
def listar_carreras(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    return db.query(Carrera).all()

@router.patch("/carreras/{id_carrera}", response_model=CarreraOut)
def actualizar_carrera(
    id_carrera: int,
    payload: CarreraUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_user)
):
    carrera = db.query(Carrera).filter(Carrera.id_carrera == id_carrera).first()
    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada")
    cambios = payload.model_dump(exclude_unset=True)
    if "nombre" in cambios and not cambios["nombre"].strip():
        raise HTTPException(status_code=422, detail="El nombre no puede estar vacío")
    if "codigo" in cambios:
        # El código es opcional: vacío significa «sin código», igual que las
        # carreras que se dan de alta solas desde la carga masiva.
        cambios["codigo"] = str(cambios["codigo"]).strip() or None
    for campo, valor in cambios.items():
        setattr(carrera, campo, valor)
    db.commit()
    db.refresh(carrera)
    registrar_auditoria(db, admin.id_usuario, "ACTUALIZAR_CARRERA", "carreras", f"Carrera {carrera.nombre}")
    return carrera


@router.delete("/carreras/{id_carrera}", status_code=204)
def eliminar_carrera(
    id_carrera: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    carrera = db.query(Carrera).filter(Carrera.id_carrera == id_carrera).first()
    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada")
    examenes = db.query(Examen).filter(Examen.id_carrera == id_carrera).count()
    inscripciones = db.query(Inscripcion).filter(Inscripcion.id_carrera == id_carrera).count()
    if examenes or inscripciones:
        raise HTTPException(
            status_code=409,
            detail=(
                f"No se puede eliminar: la carrera tiene {examenes} examen(es) "
                f"y {inscripciones} inscripción(es)."
            ),
        )
    nombre = carrera.nombre
    db.delete(carrera)
    db.commit()
    registrar_auditoria(db, admin.id_usuario, "ELIMINAR_CARRERA", "carreras", f"Carrera {nombre}")

# GESTIONES
@router.post("/gestiones", response_model=GestionOut)
def crear_gestion(payload: GestionCreate, db: Session = Depends(get_db), admin: Usuario = Depends(get_current_user)):
    if payload.fecha_fin < payload.fecha_inicio:
        raise HTTPException(status_code=422, detail="La fecha fin no puede ser anterior a la fecha inicio")
    if db.query(Gestion).filter(Gestion.nombre == payload.nombre).first():
        raise HTTPException(status_code=409, detail="Ya existe una gestión con ese nombre")
    gestion = Gestion(**payload.model_dump())
    db.add(gestion)
    db.commit()
    db.refresh(gestion)
    registrar_auditoria(db, admin.id_usuario, "CREAR_GESTION", "gestiones", f"Gestión {gestion.nombre}")
    return gestion

@router.get("/gestiones", response_model=List[GestionOut])
def listar_gestiones(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    return db.query(Gestion).all()

@router.patch("/gestiones/{id_gestion}", response_model=GestionOut)
def actualizar_gestion(
    id_gestion: int,
    payload: GestionUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_user)
):
    gestion = db.query(Gestion).filter(Gestion.id_gestion == id_gestion).first()
    if not gestion:
        raise HTTPException(status_code=404, detail="Gestión no encontrada")
    cambios = payload.model_dump(exclude_unset=True)

    fecha_inicio = cambios.get("fecha_inicio", gestion.fecha_inicio)
    fecha_fin = cambios.get("fecha_fin", gestion.fecha_fin)
    if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
        raise HTTPException(status_code=422, detail="La fecha fin no puede ser anterior a la fecha inicio")

    nuevo_nombre = cambios.get("nombre")
    if nuevo_nombre is not None:
        if not nuevo_nombre.strip():
            raise HTTPException(status_code=422, detail="El nombre no puede estar vacío")
        duplicada = db.query(Gestion).filter(
            Gestion.nombre == nuevo_nombre,
            Gestion.id_gestion != id_gestion
        ).first()
        if duplicada:
            raise HTTPException(status_code=409, detail="Ya existe una gestión con ese nombre")

    for campo, valor in cambios.items():
        setattr(gestion, campo, valor)
    db.commit()
    db.refresh(gestion)
    registrar_auditoria(db, admin.id_usuario, "ACTUALIZAR_GESTION", "gestiones", f"Gestión {gestion.nombre}")
    return gestion


@router.delete("/gestiones/{id_gestion}", status_code=204)
def eliminar_gestion(
    id_gestion: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    gestion = db.query(Gestion).filter(Gestion.id_gestion == id_gestion).first()
    if not gestion:
        raise HTTPException(status_code=404, detail="Gestión no encontrada")
    examenes = db.query(Examen).filter(Examen.id_gestion == id_gestion).count()
    inscripciones = db.query(Inscripcion).filter(Inscripcion.id_gestion == id_gestion).count()
    if examenes or inscripciones:
        raise HTTPException(
            status_code=409,
            detail=(
                f"No se puede eliminar: la gestión tiene {examenes} examen(es) "
                f"y {inscripciones} inscripción(es)."
            ),
        )
    nombre = gestion.nombre
    db.delete(gestion)
    db.commit()
    registrar_auditoria(db, admin.id_usuario, "ELIMINAR_GESTION", "gestiones", f"Gestión {nombre}")

# BLOQUES Y PISOS
def _etiqueta_piso(piso: Piso | None) -> str | None:
    if piso is None:
        return None
    return piso.nombre or f"Piso {piso.numero}"


def _aula_detalle(aula: Aula, total: int = 0, habilitados: int = 0) -> AulaDetalleOut:
    piso = aula.piso
    bloque = piso.bloque if piso else None
    partes = []
    if bloque is not None:
        partes.append(bloque.nombre)
    etiqueta = _etiqueta_piso(piso)
    if etiqueta:
        partes.append(etiqueta)
    ubicacion_completa = " · ".join(partes) if partes else aula.ubicacion
    return AulaDetalleOut(
        id_aula=aula.id_aula,
        nombre=aula.nombre,
        id_piso=aula.id_piso,
        piso_numero=piso.numero if piso else None,
        piso_nombre=_etiqueta_piso(piso),
        id_bloque=bloque.id_bloque if bloque else None,
        bloque_nombre=bloque.nombre if bloque else None,
        bloque_direccion=bloque.direccion if bloque else None,
        ubicacion=aula.ubicacion,
        ubicacion_completa=ubicacion_completa,
        capacidad=aula.capacidad,
        activa=aula.activa,
        total_asientos=total,
        asientos_habilitados=habilitados,
    )


def _conteos_asientos(db: Session, ids_aulas: list[int]) -> dict:
    if not ids_aulas:
        return {}
    totales = dict(db.query(
        Asiento.id_aula, func.count(Asiento.id_asiento)
    ).filter(Asiento.id_aula.in_(ids_aulas)).group_by(Asiento.id_aula).all())
    habilitados = dict(db.query(
        Asiento.id_aula, func.count(Asiento.id_asiento)
    ).filter(
        Asiento.id_aula.in_(ids_aulas),
        Asiento.habilitado.is_(True),
    ).group_by(Asiento.id_aula).all())
    return {
        id_aula: (int(totales.get(id_aula, 0)), int(habilitados.get(id_aula, 0)))
        for id_aula in ids_aulas
    }


@router.get("/bloques", response_model=List[BloqueOut])
def listar_bloques(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    return db.query(Bloque).order_by(Bloque.nombre).all()


@router.post("/bloques", response_model=BloqueOut)
def crear_bloque(
    payload: BloqueCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    nombre = payload.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=422, detail="El nombre del bloque es obligatorio")
    bloque = Bloque(
        nombre=nombre,
        direccion=payload.direccion,
        referencia=payload.referencia,
        activo=payload.activo,
    )
    db.add(bloque)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ya existe un bloque con ese nombre")
    db.refresh(bloque)
    registrar_auditoria(db, admin.id_usuario, "CREAR_BLOQUE", "bloques", f"Bloque {bloque.nombre}")
    return bloque


@router.patch("/bloques/{id_bloque}", response_model=BloqueOut)
def actualizar_bloque(
    id_bloque: int,
    payload: BloqueUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    bloque = db.query(Bloque).filter(Bloque.id_bloque == id_bloque).first()
    if not bloque:
        raise HTTPException(status_code=404, detail="Bloque no encontrado")
    cambios = payload.model_dump(exclude_unset=True)
    if "nombre" in cambios:
        cambios["nombre"] = (cambios["nombre"] or "").strip()
        if not cambios["nombre"]:
            raise HTTPException(status_code=422, detail="El nombre del bloque es obligatorio")
    for campo, valor in cambios.items():
        setattr(bloque, campo, valor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ya existe un bloque con ese nombre")
    db.refresh(bloque)
    registrar_auditoria(db, admin.id_usuario, "ACTUALIZAR_BLOQUE", "bloques", f"Bloque {bloque.nombre}")
    return bloque


@router.delete("/bloques/{id_bloque}", status_code=204)
def eliminar_bloque(
    id_bloque: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    bloque = db.query(Bloque).filter(Bloque.id_bloque == id_bloque).first()
    if not bloque:
        raise HTTPException(status_code=404, detail="Bloque no encontrado")
    pisos = db.query(Piso).filter(Piso.id_bloque == id_bloque).count()
    if pisos:
        raise HTTPException(
            status_code=409,
            detail=f"No se puede eliminar: el bloque tiene {pisos} piso(s). Elimínalos primero.",
        )
    nombre = bloque.nombre
    db.delete(bloque)
    db.commit()
    registrar_auditoria(db, admin.id_usuario, "ELIMINAR_BLOQUE", "bloques", f"Bloque {nombre}")


@router.get("/bloques/{id_bloque}/pisos", response_model=List[PisoOut])
def listar_pisos(
    id_bloque: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    if not db.query(Bloque).filter(Bloque.id_bloque == id_bloque).first():
        raise HTTPException(status_code=404, detail="Bloque no encontrado")
    return db.query(Piso).filter(Piso.id_bloque == id_bloque).order_by(Piso.numero).all()


@router.post("/bloques/{id_bloque}/pisos", response_model=PisoOut)
def crear_piso(
    id_bloque: int,
    payload: PisoCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    bloque = db.query(Bloque).filter(Bloque.id_bloque == id_bloque).first()
    if not bloque:
        raise HTTPException(status_code=404, detail="Bloque no encontrado")
    if payload.numero < 0:
        raise HTTPException(status_code=422, detail="El número de piso no puede ser negativo")
    piso = Piso(
        id_bloque=id_bloque,
        numero=payload.numero,
        nombre=payload.nombre,
        descripcion=payload.descripcion,
        activo=payload.activo,
    )
    db.add(piso)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Ese número de piso ya existe en el bloque"
        )
    db.refresh(piso)
    registrar_auditoria(
        db, admin.id_usuario, "CREAR_PISO", "pisos",
        f"{bloque.nombre} - Piso {piso.numero}",
    )
    return piso


@router.patch("/pisos/{id_piso}", response_model=PisoOut)
def actualizar_piso(
    id_piso: int,
    payload: PisoUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    piso = db.query(Piso).filter(Piso.id_piso == id_piso).first()
    if not piso:
        raise HTTPException(status_code=404, detail="Piso no encontrado")
    cambios = payload.model_dump(exclude_unset=True)
    if "id_bloque" in cambios:
        bloque = db.query(Bloque).filter(Bloque.id_bloque == cambios["id_bloque"]).first()
        if not bloque:
            raise HTTPException(status_code=404, detail="Bloque no encontrado")
    if "numero" in cambios and cambios["numero"] < 0:
        raise HTTPException(status_code=422, detail="El número de piso no puede ser negativo")
    for campo, valor in cambios.items():
        setattr(piso, campo, valor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Ese número de piso ya existe en el bloque"
        )
    db.refresh(piso)
    registrar_auditoria(db, admin.id_usuario, "ACTUALIZAR_PISO", "pisos", f"Piso {piso.id_piso}")
    return piso


@router.delete("/pisos/{id_piso}", status_code=204)
def eliminar_piso(
    id_piso: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    piso = db.query(Piso).filter(Piso.id_piso == id_piso).first()
    if not piso:
        raise HTTPException(status_code=404, detail="Piso no encontrado")
    aulas = db.query(Aula).filter(Aula.id_piso == id_piso).count()
    if aulas:
        raise HTTPException(
            status_code=409,
            detail=f"No se puede eliminar: el piso tiene {aulas} aula(s). Elimínalas primero.",
        )
    db.delete(piso)
    db.commit()
    registrar_auditoria(db, admin.id_usuario, "ELIMINAR_PISO", "pisos", f"Piso {id_piso}")


@router.get("/infraestructura")
def arbol_infraestructura(
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    """Árbol completo bloques -> pisos -> aulas para la pantalla de infraestructura."""
    bloques = db.query(Bloque).order_by(Bloque.nombre).all()
    pisos = db.query(Piso).order_by(Piso.id_bloque, Piso.numero).all()
    aulas = db.query(Aula).options(
        joinedload(Aula.piso)
    ).order_by(Aula.nombre).all()
    conteos = _conteos_asientos(db, [aula.id_aula for aula in aulas])

    aulas_por_piso = {}
    for aula in aulas:
        if aula.id_piso is None:
            continue
        total, habilitados = conteos.get(aula.id_aula, (0, 0))
        aulas_por_piso.setdefault(aula.id_piso, []).append({
            "id_aula": aula.id_aula,
            "id_piso": aula.id_piso,
            "nombre": aula.nombre,
            "capacidad": aula.capacidad,
            "activa": aula.activa,
            "total_asientos": total,
            "asientos_habilitados": habilitados,
        })

    pisos_por_bloque = {}
    for piso in pisos:
        pisos_por_bloque.setdefault(piso.id_bloque, []).append({
            "id_piso": piso.id_piso,
            "numero": piso.numero,
            "nombre": _etiqueta_piso(piso),
            "descripcion": piso.descripcion,
            "activo": piso.activo,
            "aulas": aulas_por_piso.get(piso.id_piso, []),
        })

    sin_asignar = [
        {
            "id_aula": aula.id_aula,
            "id_piso": aula.id_piso,
            "nombre": aula.nombre,
            "capacidad": aula.capacidad,
            "activa": aula.activa,
            "total_asientos": conteos.get(aula.id_aula, (0, 0))[0],
            "asientos_habilitados": conteos.get(aula.id_aula, (0, 0))[1],
        }
        for aula in aulas if aula.id_piso is None
    ]

    return {
        "bloques": [
            {
                "id_bloque": bloque.id_bloque,
                "nombre": bloque.nombre,
                "direccion": bloque.direccion,
                "referencia": bloque.referencia,
                "activo": bloque.activo,
                "pisos": pisos_por_bloque.get(bloque.id_bloque, []),
            }
            for bloque in bloques
        ],
        "aulas_sin_piso": sin_asignar,
    }


# Importación de la nómina de ambientes
from fastapi import File, UploadFile
from zipfile import BadZipFile
from app.services.importar_ambientes import leer_ambientes, importar_ambientes

# AULAS Y ASIENTOS
@router.post("/aulas/importar-excel")
def importar_aulas_excel(file: UploadFile = File(...), db: Session = Depends(get_db),
                         admin: Usuario = Depends(require_super_admin)):
    try:
        resultado = importar_ambientes(db, leer_ambientes(file.file.read()))
        db.commit()
        return resultado
    except (ValueError, BadZipFile) as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="La infraestructura tiene un conflicto de datos.") from error


@router.post("/aulas", response_model=AulaOut)
def crear_aula(payload: AulaCreate, db: Session = Depends(get_db), admin: Usuario = Depends(get_current_user)):
    if payload.id_piso is None:
        raise HTTPException(status_code=422, detail="Selecciona el bloque y piso del aula")
    piso = db.query(Piso).options(joinedload(Piso.bloque)).filter(
        Piso.id_piso == payload.id_piso
    ).first()
    if not piso:
        raise HTTPException(status_code=404, detail="Piso no encontrado")
    if not piso.activo or not piso.bloque.activo:
        raise HTTPException(status_code=409, detail="El piso o el bloque están deshabilitados")

    data = payload.model_dump()
    generar_auto = data.pop("generar_asientos_auto", True)
    aula = Aula(**data)
    db.add(aula)
    try:
        db.flush()
        if generar_auto:
            asientos = [
                Asiento(id_aula=aula.id_aula, numero_asiento=i, habilitado=True)
                for i in range(1, aula.capacidad + 1)
            ]
            db.bulk_save_objects(asientos)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ya existe un aula con ese nombre en el piso seleccionado",
        )
    db.refresh(aula)
    registrar_auditoria(db, admin.id_usuario, "CREAR_AULA", "aulas", f"Aula {aula.nombre} con capacidad {aula.capacidad}")
    return aula

@router.get("/aulas/{id_aula}/asientos", response_model=List[AsientoOut])
def listar_asientos(id_aula: int, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    return db.query(Asiento).filter(Asiento.id_aula == id_aula).order_by(Asiento.numero_asiento).all()


@router.post("/aulas/{id_aula}/asientos", response_model=List[AsientoOut])
def crear_asientos(
    id_aula: int,
    payload: AsientosCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    aula = db.query(Aula).filter(Aula.id_aula == id_aula).first()
    if not aula:
        raise HTTPException(status_code=404, detail="Aula no encontrada")
    existentes = {
        asiento.numero_asiento for asiento in db.query(Asiento).filter(
            Asiento.id_aula == id_aula
        ).all()
    }
    nuevos = []
    for numero in range(payload.numero_inicial, payload.numero_inicial + payload.cantidad):
        if numero not in existentes:
            nuevos.append(Asiento(
                id_aula=id_aula,
                numero_asiento=numero,
                habilitado=True
            ))
    if not nuevos:
        raise HTTPException(status_code=409, detail="Todos los números solicitados ya existen")
    db.add_all(nuevos)
    db.commit()
    for asiento in nuevos:
        db.refresh(asiento)
    registrar_auditoria(
        db, admin.id_usuario, "CREAR_ASIENTOS", "asientos",
        f"Aula {aula.nombre}: {len(nuevos)} asientos creados"
    )
    return nuevos


@router.patch("/aulas/{id_aula}", response_model=AulaOut)
def actualizar_aula(
    id_aula: int,
    payload: AulaUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    from app.models.asignacion import Asignacion
    aula = db.query(Aula).filter(Aula.id_aula == id_aula).first()
    if not aula:
        raise HTTPException(status_code=404, detail="Aula no encontrada")
    cambios = payload.model_dump(exclude_unset=True)
    if "capacidad" in cambios and cambios["capacidad"] <= 0:
        raise HTTPException(status_code=422, detail="La capacidad debe ser mayor que cero")
    if "id_piso" in cambios:
        if cambios["id_piso"] is None:
            raise HTTPException(status_code=422, detail="Selecciona el bloque y piso del aula")
        piso = db.query(Piso).filter(Piso.id_piso == cambios["id_piso"]).first()
        if not piso:
            raise HTTPException(status_code=404, detail="Piso no encontrado")

    # Sincronizar la cantidad de asientos con la capacidad indicada.
    if "capacidad" in cambios:
        objetivo = cambios["capacidad"]
        asientos = db.query(Asiento).filter(
            Asiento.id_aula == id_aula
        ).order_by(Asiento.numero_asiento).all()
        actual = len(asientos)

        if objetivo > actual:
            # Agregar los asientos faltantes con numeración consecutiva.
            usados = {a.numero_asiento for a in asientos}
            numero = (max(usados) + 1) if usados else 1
            for _ in range(objetivo - actual):
                while numero in usados:
                    numero += 1
                db.add(Asiento(id_aula=id_aula, numero_asiento=numero, habilitado=True))
                usados.add(numero)
                numero += 1
        elif objetivo < actual:
            # Quitar los asientos de numeración más alta, salvo que tengan asignaciones.
            a_eliminar = asientos[objetivo:]
            con_asignacion = [
                a for a in a_eliminar
                if db.query(Asignacion).filter(Asignacion.id_asiento == a.id_asiento).first()
            ]
            if con_asignacion:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "No se puede reducir la capacidad: "
                        f"{len(con_asignacion)} asiento(s) a eliminar tienen asignaciones de exámenes."
                    )
                )
            for a in a_eliminar:
                db.delete(a)

    for campo, valor in cambios.items():
        setattr(aula, campo, valor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ya existe un aula con ese nombre en el piso seleccionado",
        )
    db.refresh(aula)
    registrar_auditoria(
        db, admin.id_usuario, "ACTUALIZAR_AULA", "aulas",
        f"Aula {aula.nombre} (capacidad {aula.capacidad})"
    )
    return aula


@router.patch("/asientos/{id_asiento}/habilitado", response_model=AsientoOut)
def cambiar_estado_asiento(
    id_asiento: int,
    habilitado: bool,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    asiento = db.query(Asiento).filter(Asiento.id_asiento == id_asiento).first()
    if not asiento:
        raise HTTPException(status_code=404, detail="Asiento no encontrado")
    asiento.habilitado = habilitado
    db.commit()
    db.refresh(asiento)
    registrar_auditoria(db, admin.id_usuario, "CAMBIAR_ASIENTO", "asientos", f"Asiento {id_asiento}: {habilitado}")
    return asiento


@router.patch("/asientos/{id_asiento}", response_model=AsientoOut)
def actualizar_asiento(
    id_asiento: int,
    payload: AsientoUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    asiento = db.query(Asiento).filter(Asiento.id_asiento == id_asiento).first()
    if not asiento:
        raise HTTPException(status_code=404, detail="Asiento no encontrado")
    cambios = payload.model_dump(exclude_unset=True)
    if "numero_asiento" in cambios and cambios["numero_asiento"] <= 0:
        raise HTTPException(status_code=422, detail="El número de asiento debe ser mayor que cero")
    if "numero_asiento" in cambios and cambios["numero_asiento"] != asiento.numero_asiento:
        duplicado = db.query(Asiento).filter(
            Asiento.id_aula == asiento.id_aula,
            Asiento.numero_asiento == cambios["numero_asiento"],
            Asiento.id_asiento != id_asiento
        ).first()
        if duplicado:
            raise HTTPException(status_code=409, detail="Ya existe un asiento con ese número en el aula")
    for campo, valor in cambios.items():
        setattr(asiento, campo, valor)
    db.commit()
    db.refresh(asiento)
    registrar_auditoria(db, admin.id_usuario, "ACTUALIZAR_ASIENTO", "asientos", f"Asiento {id_asiento}")
    return asiento


@router.delete("/asientos/{id_asiento}", status_code=204)
def eliminar_asiento(
    id_asiento: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    from app.models.asignacion import Asignacion
    asiento = db.query(Asiento).filter(Asiento.id_asiento == id_asiento).first()
    if not asiento:
        raise HTTPException(status_code=404, detail="Asiento no encontrado")
    asignaciones = db.query(Asignacion).filter(Asignacion.id_asiento == id_asiento).count()
    if asignaciones:
        raise HTTPException(
            status_code=409,
            detail=f"No se puede eliminar: el asiento tiene {asignaciones} asignación(es). Deshabilítelo en su lugar."
        )
    db.delete(asiento)
    db.commit()
    registrar_auditoria(db, admin.id_usuario, "ELIMINAR_ASIENTO", "asientos", f"Asiento {id_asiento}")


@router.get("/aulas", response_model=List[AulaDetalleOut])
def listar_aulas(
    id_bloque: int | None = Query(None),
    id_piso: int | None = Query(None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    consulta = db.query(Aula).options(
        joinedload(Aula.piso).joinedload(Piso.bloque)
    )
    if id_piso is not None:
        consulta = consulta.filter(Aula.id_piso == id_piso)
    elif id_bloque is not None:
        consulta = consulta.join(Piso, Piso.id_piso == Aula.id_piso).filter(
            Piso.id_bloque == id_bloque
        )
    aulas = consulta.order_by(Aula.nombre).all()
    conteos = _conteos_asientos(db, [aula.id_aula for aula in aulas])
    return [
        _aula_detalle(aula, *conteos.get(aula.id_aula, (0, 0)))
        for aula in aulas
    ]


@router.get("/aulas/{id_aula}", response_model=AulaDetalleOut)
def detalle_aula(id_aula: int, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    aula = db.query(Aula).options(
        joinedload(Aula.piso).joinedload(Piso.bloque)
    ).filter(Aula.id_aula == id_aula).first()
    if not aula:
        raise HTTPException(status_code=404, detail="Aula no encontrada")
    conteos = _conteos_asientos(db, [aula.id_aula])
    return _aula_detalle(aula, *conteos.get(aula.id_aula, (0, 0)))


@router.delete("/aulas/{id_aula}", status_code=204)
def eliminar_aula(
    id_aula: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin)
):
    from app.models.asignacion import Asignacion
    aula = db.query(Aula).filter(Aula.id_aula == id_aula).first()
    if not aula:
        raise HTTPException(status_code=404, detail="Aula no encontrada")
    asignaciones = db.query(Asignacion).filter(Asignacion.id_aula == id_aula).count()
    if asignaciones:
        raise HTTPException(
            status_code=409,
            detail=f"No se puede eliminar: el aula tiene {asignaciones} asignación(es) de exámenes. Deshabilítela en su lugar."
        )
    nombre = aula.nombre
    db.delete(aula)
    db.commit()
    registrar_auditoria(db, admin.id_usuario, "ELIMINAR_AULA", "aulas", f"Aula {nombre}")

# EXAMENES
@router.post("/examenes", response_model=ExamenOut)
def crear_examen(payload: ExamenCreate, db: Session = Depends(get_db), admin: Usuario = Depends(get_current_user)):
    if payload.hora_fin <= payload.hora_inicio:
        raise HTTPException(status_code=400, detail="La hora fin debe ser posterior a la de inicio")
    carrera = db.query(Carrera).filter(Carrera.id_carrera == payload.id_carrera).first()
    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada")
    if not carrera.activa:
        raise HTTPException(status_code=409, detail="La carrera está inactiva")
    gestion = db.query(Gestion).filter(Gestion.id_gestion == payload.id_gestion).first()
    if not gestion:
        raise HTTPException(status_code=404, detail="Gestión no encontrada")
    if payload.fecha < gestion.fecha_inicio or payload.fecha > gestion.fecha_fin:
        raise HTTPException(status_code=422, detail="La fecha del examen está fuera del rango de la gestión")
    examen = Examen(**payload.model_dump())
    db.add(examen)
    db.commit()
    db.refresh(examen)
    registrar_auditoria(db, admin.id_usuario, "CREAR_EXAMEN", "examenes", f"Materia {examen.materia}")
    return examen


@router.get("/examenes", response_model=List[ExamenOut])
def listar_examenes(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    return db.query(Examen).order_by(Examen.fecha.desc(), Examen.hora_inicio).all()

@router.patch("/examenes/{id_examen}", response_model=ExamenOut)
def actualizar_examen(
    id_examen: int,
    payload: ExamenUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_user)
):
    examen = db.query(Examen).filter(Examen.id_examen == id_examen).first()
    if not examen:
        raise HTTPException(status_code=404, detail="Examen no encontrado")
    cambios = payload.model_dump(exclude_unset=True)

    id_carrera = cambios.get("id_carrera", examen.id_carrera)
    id_gestion = cambios.get("id_gestion", examen.id_gestion)
    carrera = db.query(Carrera).filter(Carrera.id_carrera == id_carrera).first()
    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada")
    if not carrera.activa:
        raise HTTPException(status_code=409, detail="La carrera está inactiva")
    gestion = db.query(Gestion).filter(Gestion.id_gestion == id_gestion).first()
    if not gestion:
        raise HTTPException(status_code=404, detail="Gestión no encontrada")

    hora_inicio = cambios.get("hora_inicio", examen.hora_inicio)
    hora_fin = cambios.get("hora_fin", examen.hora_fin)
    if hora_fin <= hora_inicio:
        raise HTTPException(status_code=400, detail="La hora fin debe ser posterior a la de inicio")

    fecha = cambios.get("fecha", examen.fecha)
    if gestion.fecha_inicio and gestion.fecha_fin and (
        fecha < gestion.fecha_inicio or fecha > gestion.fecha_fin
    ):
        raise HTTPException(status_code=422, detail="La fecha del examen está fuera del rango de la gestión")

    for campo, valor in cambios.items():
        setattr(examen, campo, valor)
    db.commit()
    db.refresh(examen)
    registrar_auditoria(db, admin.id_usuario, "ACTUALIZAR_EXAMEN", "examenes", f"Materia {examen.materia}")
    return examen


@router.delete("/examenes/{id_examen}", status_code=204)
def eliminar_examen(
    id_examen: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_super_admin),
):
    examen = db.query(Examen).filter(Examen.id_examen == id_examen).first()
    if not examen:
        raise HTTPException(status_code=404, detail="Examen no encontrado")
    asignaciones = db.query(Asignacion).filter(Asignacion.id_examen == id_examen).count()
    registros = db.query(RegistroIngreso).filter(RegistroIngreso.id_examen == id_examen).count()
    if asignaciones or registros:
        raise HTTPException(
            status_code=409,
            detail=(
                f"No se puede eliminar: el examen tiene {asignaciones} asignación(es) "
                f"y {registros} registro(s) de ingreso."
            ),
        )
    materia = examen.materia
    db.delete(examen)
    db.commit()
    registrar_auditoria(db, admin.id_usuario, "ELIMINAR_EXAMEN", "examenes", f"Examen {materia}")


@router.get("/auditoria")
def listar_auditoria(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    accion: str | None = Query(None, max_length=100),
    entidad: str | None = Query(None, max_length=100),
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_super_admin)
):
    query = db.query(Auditoria).options(joinedload(Auditoria.usuario))
    if accion:
        query = query.filter(Auditoria.accion.ilike(f"%{accion}%"))
    if entidad:
        query = query.filter(Auditoria.entidad_afectada.ilike(f"%{entidad}%"))
    registros = query.order_by(Auditoria.fecha_hora.desc()).offset(skip).limit(limit).all()
    return [
        {
            "id_auditoria": registro.id_auditoria,
            "id_usuario": registro.id_usuario,
            "usuario_nombre": (
                registro.usuario.nombre_completo
                if registro.usuario else f"Usuario {registro.id_usuario}"
            ),
            "usuario": registro.usuario.usuario if registro.usuario else None,
            "accion": registro.accion,
            "entidad_afectada": registro.entidad_afectada,
            "detalle": registro.detalle,
            "fecha_hora": registro.fecha_hora,
        }
        for registro in registros
    ]

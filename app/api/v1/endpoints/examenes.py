import threading
import time
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from pydantic import BaseModel, Field
from sqlalchemy import distinct, func

from app.core.database import get_db
from app.api.deps import get_current_user, require_app_key, registrar_auditoria
from app.models.usuario import Usuario, RolUsuario
from app.models.academico import Carrera, Examen
from app.models.asignacion import Asignacion, Inscripcion
from app.models.infraestructura import Aula, Asiento, Piso
from app.models.postulante import Postulante
from app.models.biometria import Huella, Rostro
from app.models.marcacion import RegistroIngreso, ResultadoMarcacion

router = APIRouter(prefix="/examenes", tags=["Examenes"])

class ToleranciaUpdate(BaseModel):
    tolerancia_minutos: int = Field(ge=0, le=180)


@router.get("/{id_examen}/postulantes")
def listar_postulantes_examen(
    id_examen: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user)
):
    examen = db.query(Examen).filter(Examen.id_examen == id_examen).first()
    if not examen:
        raise HTTPException(status_code=404, detail="Examen no encontrado")

    inscritos = db.query(Postulante, Inscripcion).join(
        Inscripcion, Inscripcion.id_postulante == Postulante.id_postulante
    ).filter(
        Inscripcion.id_gestion == examen.id_gestion,
        Inscripcion.id_carrera == examen.id_carrera
    ).all()
    if not inscritos:
        return []

    ids_postulante = [postulante.id_postulante for postulante, _ in inscritos]
    ids_inscripcion = [inscripcion.id_inscripcion for _, inscripcion in inscritos]

    huellas_por_postulante = {}
    for huella in db.query(
        Huella.id_huella,
        Huella.id_postulante,
        Huella.tipo_dedo,
        Huella.habilitada,
    ).filter(
        Huella.id_postulante.in_(ids_postulante)
    ).order_by(Huella.id_postulante, Huella.tipo_dedo).all():
        huellas_por_postulante.setdefault(huella.id_postulante, []).append(huella)

    rostro_por_postulante = {}
    for rostro in db.query(
        Rostro.id_rostro,
        Rostro.id_postulante,
        Rostro.habilitada,
    ).filter(
        Rostro.id_postulante.in_(ids_postulante)
    ).order_by(Rostro.id_postulante, Rostro.fecha_registro.desc()).all():
        rostro_por_postulante.setdefault(rostro.id_postulante, rostro)

    asignacion_por_inscripcion = {}
    for asignacion in db.query(Asignacion).options(
        joinedload(Asignacion.aula).joinedload(Aula.piso).joinedload(Piso.bloque),
        joinedload(Asignacion.asiento),
    ).filter(
        Asignacion.id_inscripcion.in_(ids_inscripcion),
        Asignacion.id_examen == id_examen
    ).all():
        asignacion_por_inscripcion.setdefault(asignacion.id_inscripcion, asignacion)

    resultado = []
    for postulante, inscripcion in inscritos:
        huellas = huellas_por_postulante.get(postulante.id_postulante, [])
        rostro = rostro_por_postulante.get(postulante.id_postulante)
        asignacion = asignacion_por_inscripcion.get(inscripcion.id_inscripcion)
        aula = asignacion.aula if asignacion else None
        piso = aula.piso if aula else None
        bloque = piso.bloque if piso else None
        resultado.append({
            "id_postulante": postulante.id_postulante,
            "id_inscripcion": inscripcion.id_inscripcion,
            "ci": postulante.ci,
            "nombre_completo": f"{postulante.nombres} {postulante.apellidos}",
            "estado_inscripcion": inscripcion.estado,
            "huellas": [
                {"id_huella": h.id_huella, "tipo_dedo": h.tipo_dedo, "habilitada": h.habilitada}
                for h in huellas
            ],
            "id_rostro": rostro.id_rostro if rostro else None,
            "rostro_habilitado": bool(rostro and rostro.habilitada),
            "id_asignacion": asignacion.id_asignacion if asignacion else None,
            "numero_asiento": asignacion.asiento.numero_asiento if asignacion and asignacion.asiento else None,
            "nombre_aula": aula.nombre if aula else None,
            "nombre_bloque": bloque.nombre if bloque else None,
            "nombre_piso": (
                (piso.nombre or f"Piso {piso.numero}") if piso else None
            ),
        })
    return resultado

def verificar_es_admin(usuario: Usuario):
    roles_permitidos = [RolUsuario.SUPER_ADMIN, RolUsuario.ADMIN]
    if usuario.rol not in roles_permitidos:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operación permitida únicamente para administradores."
        )
    return usuario

@router.patch("/{id_examen}/tolerancia")
def actualizar_tolerancia(
    id_examen: int,
    payload: ToleranciaUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    verificar_es_admin(current_user)
    
    examen = db.query(Examen).filter(Examen.id_examen == id_examen).first()
    if not examen:
        raise HTTPException(status_code=404, detail="Examen no encontrado")

    examen.tolerancia_minutos = payload.tolerancia_minutos
    db.commit()
    registrar_auditoria(
        db,
        current_user.id_usuario,
        "ACTUALIZAR_TOLERANCIA",
        "examenes",
        f"Examen {id_examen}: tolerancia={payload.tolerancia_minutos} minutos"
    )
    return {"id_examen": id_examen, "tolerancia_minutos": examen.tolerancia_minutos}

@router.get("/{id_examen}/contador")
def obtener_contador(
    id_examen: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_app_key)
):
    examen = db.query(Examen).filter(Examen.id_examen == id_examen).first()
    if not examen:
        raise HTTPException(status_code=404, detail="Examen no encontrado")

    # Total de postulantes con inscripción habilitada para la carrera/gestión del examen
    total_asignados = db.query(Inscripcion).filter(
        Inscripcion.id_gestion == examen.id_gestion,
        Inscripcion.id_carrera == examen.id_carrera,
        Inscripcion.estado == "HABILITADO"
    ).count()

    ingresados = db.query(distinct(RegistroIngreso.id_inscripcion)).filter(
        RegistroIngreso.id_examen == id_examen,
        RegistroIngreso.resultado == ResultadoMarcacion.ACEPTADO
    ).count()

    ultimos = db.query(RegistroIngreso).filter(
        RegistroIngreso.id_examen == id_examen
    ).order_by(RegistroIngreso.fecha_hora.desc()).limit(10).all()

    ultimos_data = [
        {
            "hora": r.fecha_hora.strftime("%H:%M:%S"),
            "metodo": r.metodo.value if hasattr(r.metodo, 'value') else str(r.metodo),
            "resultado": r.resultado.value if hasattr(r.resultado, 'value') else str(r.resultado),
            "estacion": r.estacion or "Estación"
        }
        for r in ultimos
    ]

    porcentaje = round((ingresados / total_asignados * 100), 1) if total_asignados > 0 else 0.0

    return {
        "id_examen": examen.id_examen,
        "materia": examen.materia,
        "total": total_asignados,
        "ingresados": ingresados,
        "total_asignados": total_asignados,
        "total_ingresados": ingresados,
        "total_pendientes": max(0, total_asignados - ingresados),
        "porcentaje": porcentaje,
        "porcentaje_asistencia": porcentaje,
        "ultimos_ingresos": ultimos_data
    }


@router.get("/activos-ahora")
def examenes_activos_ahora(
    db: Session = Depends(get_db),
    _: None = Depends(require_app_key)
):
    ahora = datetime.now()
    examenes = db.query(Examen).filter(Examen.fecha == ahora.date()).all()
    activos = []
    for examen in examenes:
        inicio = datetime.combine(examen.fecha, examen.hora_inicio)
        cierre = datetime.combine(examen.fecha, examen.hora_fin) + timedelta(
            minutes=examen.tolerancia_minutos or 0
        )
        if inicio <= ahora <= cierre:
            activos.append({
                "id_examen": examen.id_examen,
                "materia": examen.materia,
                "id_carrera": examen.id_carrera,
                "carrera": examen.carrera.nombre if examen.carrera else None,
                "id_gestion": examen.id_gestion,
                "fecha": examen.fecha,
                "hora_inicio": examen.hora_inicio,
                "hora_fin": examen.hora_fin,
                "tolerancia_minutos": examen.tolerancia_minutos,
                "cierra_a_las": cierre.strftime("%H:%M")
            })
    return {"activos": activos}


# Los contadores se piden desde cada estación cada pocos segundos. Se calculan una
# vez y se reparten a todas durante unos segundos, en vez de repetir las consultas.
_CONTADORES_TTL_S = 3.0
_contadores_cache = {"t": 0.0, "datos": None}
_contadores_lock = threading.Lock()


@router.get("/activos-ahora/contadores")
def contadores_examenes_activos(
    db: Session = Depends(get_db),
    _: None = Depends(require_app_key)
):
    datos = _contadores_cache["datos"]
    if datos is not None and time.monotonic() - _contadores_cache["t"] < _CONTADORES_TTL_S:
        return datos
    with _contadores_lock:
        datos = _contadores_cache["datos"]
        if datos is not None and time.monotonic() - _contadores_cache["t"] < _CONTADORES_TTL_S:
            return datos
        datos = _calcular_contadores_examenes_activos(db)
        _contadores_cache["datos"] = datos
        _contadores_cache["t"] = time.monotonic()
        return datos


# Resumen del día agrupado por carrera: una sola consulta agregada por grupo,
# cacheada unos segundos para que todas las estaciones compartan el resultado.
_CONTADORES_HOY_TTL_S = 3.0
_contadores_hoy_cache = {"t": 0.0, "datos": None}
_contadores_hoy_lock = threading.Lock()


@router.get("/contadores-hoy")
def contadores_examenes_hoy(
    db: Session = Depends(get_db),
    _: None = Depends(require_app_key)
):
    datos = _contadores_hoy_cache["datos"]
    if datos is not None and time.monotonic() - _contadores_hoy_cache["t"] < _CONTADORES_HOY_TTL_S:
        return datos
    with _contadores_hoy_lock:
        datos = _contadores_hoy_cache["datos"]
        if datos is not None and time.monotonic() - _contadores_hoy_cache["t"] < _CONTADORES_HOY_TTL_S:
            return datos
        datos = _calcular_contadores_hoy(db)
        _contadores_hoy_cache["datos"] = datos
        _contadores_hoy_cache["t"] = time.monotonic()
        return datos


def _calcular_contadores_hoy(db: Session):
    hoy = datetime.now().date()
    filas = (
        db.query(Examen, Carrera.nombre)
        .join(Carrera, Carrera.id_carrera == Examen.id_carrera)
        .filter(Examen.fecha == hoy)
        .order_by(Carrera.nombre.asc(), Examen.materia.asc())
        .all()
    )

    grupos = {}
    for examen, carrera_nombre in filas:
        clave = (examen.id_gestion, examen.id_carrera)
        grupo = grupos.setdefault(clave, {
            "id_gestion": examen.id_gestion,
            "id_carrera": examen.id_carrera,
            "carrera": carrera_nombre or "Carrera",
            "materias": [],
            "examen_ids": [],
        })
        if examen.materia and examen.materia not in grupo["materias"]:
            grupo["materias"].append(examen.materia)
        grupo["examen_ids"].append(examen.id_examen)

    carreras = []
    for grupo in grupos.values():
        total = db.query(func.count(Inscripcion.id_inscripcion)).filter(
            Inscripcion.id_gestion == grupo["id_gestion"],
            Inscripcion.id_carrera == grupo["id_carrera"],
            Inscripcion.estado == "HABILITADO",
        ).scalar() or 0
        ingresados = db.query(
            func.count(distinct(RegistroIngreso.id_inscripcion))
        ).filter(
            RegistroIngreso.id_examen.in_(grupo["examen_ids"]),
            RegistroIngreso.resultado == ResultadoMarcacion.ACEPTADO,
        ).scalar() or 0
        ingresados = min(ingresados, total) if total else ingresados
        pendientes = max(0, total - ingresados)
        carreras.append({
            "id_carrera": grupo["id_carrera"],
            "carrera": grupo["carrera"],
            "materia": ", ".join(grupo["materias"]),
            "total_inscritos": total,
            "total_ingresados": ingresados,
            "total_pendientes": pendientes,
            "porcentaje_asistencia": (
                round(ingresados / total * 100, 2) if total else 0.0
            ),
        })

    total_postulantes = sum(item["total_inscritos"] for item in carreras)
    total_ingresados = sum(item["total_ingresados"] for item in carreras)
    total_pendientes = max(0, total_postulantes - total_ingresados)
    return {
        "fecha": hoy.isoformat(),
        "total_postulantes": total_postulantes,
        "total_ingresados": total_ingresados,
        "total_pendientes": total_pendientes,
        "porcentaje_asistencia": (
            round(total_ingresados / total_postulantes * 100, 2)
            if total_postulantes else 0.0
        ),
        "carreras": carreras,
    }


def _calcular_contadores_examenes_activos(db: Session):
    ahora = datetime.now()
    examenes = db.query(Examen).filter(Examen.fecha == ahora.date()).all()
    resultado = []
    for examen in examenes:
        inicio = datetime.combine(examen.fecha, examen.hora_inicio)
        cierre = datetime.combine(examen.fecha, examen.hora_fin) + timedelta(
            minutes=examen.tolerancia_minutos or 0
        )
        if not inicio <= ahora <= cierre:
            continue
        total = db.query(Inscripcion).filter(
            Inscripcion.id_gestion == examen.id_gestion,
            Inscripcion.id_carrera == examen.id_carrera,
            Inscripcion.estado == "HABILITADO"
        ).count()
        ingresados = db.query(distinct(RegistroIngreso.id_inscripcion)).filter(
            RegistroIngreso.id_examen == examen.id_examen,
            RegistroIngreso.resultado == ResultadoMarcacion.ACEPTADO
        ).count()
        asignaciones = db.query(Asignacion).filter(
            Asignacion.id_examen == examen.id_examen
        ).all()
        aula_ids = {asignacion.id_aula for asignacion in asignaciones}
        asiento_ids = {
            asignacion.id_asiento
            for asignacion in asignaciones
            if asignacion.id_asiento is not None
        }
        total_asientos = db.query(Asiento).filter(
            Asiento.id_aula.in_(aula_ids),
            Asiento.habilitado.is_(True)
        ).count() if aula_ids else 0
        asientos_ocupados = len(asiento_ids)
        asientos_libres = max(0, total_asientos - asientos_ocupados)
        porcentaje_asientos = (
            round(asientos_ocupados / total_asientos * 100, 2)
            if total_asientos else 0.0
        )
        aulas_data = []
        for aula_id in sorted(aula_ids):
            aula = db.query(Aula).filter(Aula.id_aula == aula_id).first()
            if not aula:
                continue
            aula_asientos = db.query(Asiento).filter(
                Asiento.id_aula == aula_id,
                Asiento.habilitado.is_(True),
            ).count()
            aula_asignaciones = [
                asignacion for asignacion in asignaciones
                if asignacion.id_aula == aula_id
            ]
            aula_asientos_ocupados = len({
                asignacion.id_asiento
                for asignacion in aula_asignaciones
                if asignacion.id_asiento is not None
            })
            aula_asientos_libres = max(
                0, aula_asientos - aula_asientos_ocupados
            )
            aula_ingresados = db.query(
                distinct(RegistroIngreso.id_inscripcion)
            ).join(
                Asignacion,
                Asignacion.id_asignacion == RegistroIngreso.id_asignacion,
            ).filter(
                RegistroIngreso.id_examen == examen.id_examen,
                RegistroIngreso.resultado == ResultadoMarcacion.ACEPTADO,
                Asignacion.id_aula == aula_id,
            ).count()
            aulas_data.append({
                "id_aula": aula.id_aula,
                "nombre": aula.nombre,
                "total_asientos": aula_asientos,
                "asientos_ocupados": aula_asientos_ocupados,
                "asientos_libres": aula_asientos_libres,
                "faltan_ingresar": max(
                    0, len(aula_asignaciones) - aula_ingresados
                ),
                "postulantes_ingresados": aula_ingresados,
                "porcentaje_ocupacion": (
                    round(aula_asientos_ocupados / aula_asientos * 100, 2)
                    if aula_asientos else 0.0
                ),
            })
        ultimos = db.query(RegistroIngreso).filter(
            RegistroIngreso.id_examen == examen.id_examen
        ).order_by(RegistroIngreso.fecha_hora.desc()).limit(10).all()
        resultado.append({
            "id_examen": examen.id_examen,
            "materia": examen.materia,
            "curso": examen.carrera.nombre if examen.carrera else "Curso",
            "total_asignados": total,
            "total_ingresados": ingresados,
            "total_pendientes": max(0, total - ingresados),
            "porcentaje_asistencia": round(ingresados / total * 100, 2) if total else 0.0,
            "total_asientos": total_asientos,
            "asientos_ocupados": asientos_ocupados,
            "asientos_libres": asientos_libres,
            "porcentaje_asientos": porcentaje_asientos,
            "aulas": aulas_data,
            "ultimos_ingresos": [
                {
                    "hora": registro.fecha_hora.strftime("%H:%M:%S"),
                    "metodo": (
                        registro.metodo.value
                        if hasattr(registro.metodo, "value")
                        else str(registro.metodo)
                    ),
                    "resultado": (
                        registro.resultado.value
                        if hasattr(registro.resultado, "value")
                        else str(registro.resultado)
                    ),
                    "estacion": registro.estacion or "Estación",
                }
                for registro in ultimos
            ],
        })
    return resultado
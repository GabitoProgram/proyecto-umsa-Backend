import io
from typing import Optional
from xml.sax.saxutils import escape
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from openpyxl.styles import Font
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.api.deps import get_current_user
from app.models.usuario import Usuario
from app.models.academico import Examen
from app.models.asignacion import Asignacion, Inscripcion
from app.models.postulante import Postulante
from app.models.infraestructura import Aula, Piso
from app.models.marcacion import RegistroIngreso, ResultadoMarcacion
from app.schemas.marcacion import ReporteAsistenciaOut, PostulanteReporteItem

router = APIRouter(prefix="/reportes", tags=["Reportes de Asistencia"])

FILTROS_REPORTE = {
    "todos": "Todos los postulantes",
    "asistentes": "Solo asistentes",
    "ausentes": "Solo ausentes",
}


def _normalizar_filtro(filtro: Optional[str]) -> str:
    valor = (filtro or "todos").strip().lower()
    return valor if valor in FILTROS_REPORTE else "todos"


def _aplicar_filtro_reporte(reporte: ReporteAsistenciaOut, filtro: Optional[str]) -> ReporteAsistenciaOut:
    filtro = _normalizar_filtro(filtro)
    if filtro == "asistentes":
        return reporte.model_copy(update={"ausentes": []})
    if filtro == "ausentes":
        return reporte.model_copy(update={"asistentes": []})
    return reporte


@router.get("/examen/{id_examen}", response_model=ReporteAsistenciaOut)
def generar_reporte_asistencia_examen(
    id_examen: int,
    id_aula: Optional[int] = None,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user)
):
    examen = db.query(Examen).filter(Examen.id_examen == id_examen).first()
    if not examen:
        raise HTTPException(status_code=404, detail="Examen no encontrado")

    inscripciones = db.query(Inscripcion, Postulante).join(
        Postulante, Postulante.id_postulante == Inscripcion.id_postulante
    ).filter(
        Inscripcion.id_gestion == examen.id_gestion,
        Inscripcion.id_carrera == examen.id_carrera,
        Inscripcion.estado == "HABILITADO"
    ).all()

    ids_inscripcion = [inscripcion.id_inscripcion for inscripcion, _ in inscripciones]
    asignacion_por_inscripcion = {}
    if ids_inscripcion:
        for asignacion in db.query(Asignacion).options(
            joinedload(Asignacion.aula).joinedload(Aula.piso).joinedload(Piso.bloque),
            joinedload(Asignacion.asiento),
        ).filter(
            Asignacion.id_inscripcion.in_(ids_inscripcion),
            Asignacion.id_examen == id_examen
        ).all():
            asignacion_por_inscripcion.setdefault(asignacion.id_inscripcion, asignacion)

    primer_ingreso_por_inscripcion = {}
    if ids_inscripcion:
        for ingreso in db.query(RegistroIngreso).filter(
            RegistroIngreso.id_examen == id_examen,
            RegistroIngreso.id_inscripcion.in_(ids_inscripcion),
            RegistroIngreso.resultado == ResultadoMarcacion.ACEPTADO
        ).order_by(RegistroIngreso.fecha_hora.asc()).all():
            primer_ingreso_por_inscripcion.setdefault(ingreso.id_inscripcion, ingreso)

    asistentes = []
    ausentes = []

    for inscripcion, postulante in inscripciones:
        asignacion = asignacion_por_inscripcion.get(inscripcion.id_inscripcion)
        if id_aula and (not asignacion or asignacion.id_aula != id_aula):
            continue
        aula = asignacion.aula if asignacion else None
        asiento = asignacion.asiento if asignacion else None
        bloque = aula.piso.bloque if aula and aula.piso else None

        primer_ingreso = primer_ingreso_por_inscripcion.get(inscripcion.id_inscripcion)

        item = PostulanteReporteItem(
            ci=postulante.ci,
            nombres=postulante.nombres,
            apellidos=postulante.apellidos,
            paterno=postulante.paterno, materno=postulante.materno,
            bloque=bloque.nombre if bloque else "Sin asignar",
            aula=aula.nombre if aula else "Sin asignar",
            numero_asiento=asiento.numero_asiento if asiento else 0,
            hora_ingreso=primer_ingreso.fecha_hora if primer_ingreso else None,
            metodo=primer_ingreso.metodo if primer_ingreso else None,
            score=primer_ingreso.score_similitud if primer_ingreso else None
        )

        if primer_ingreso:
            asistentes.append(item)
        else:
            ausentes.append(item)

    return ReporteAsistenciaOut(
        id_examen=examen.id_examen,
        materia=examen.materia,
        carrera=examen.carrera.nombre if examen.carrera else "Sin carrera",
        total_asistentes=len(asistentes),
        total_ausentes=len(ausentes),
        asistentes=asistentes,
        ausentes=ausentes
    )


@router.get("/examen/{id_examen}/excel")
def exportar_reporte_asistencia_excel(
    id_examen: int,
    id_aula: Optional[int] = None,
    filtro: str = "todos",
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user)
):
    reporte = _aplicar_filtro_reporte(
        generar_reporte_asistencia_examen(id_examen, id_aula, db, _),
        filtro
    )
    filas = []
    for estado, personas in (("ASISTENTE", reporte.asistentes), ("AUSENTE", reporte.ausentes)):
        for persona in personas:
            filas.append({
                "Estado": estado,
                "CI": persona.ci,
                "Nombres": persona.nombres,
                "Paterno": persona.paterno,
                "Materno": persona.materno,
                "Bloque": persona.bloque,
                "Aula": persona.aula,
                "Asiento": persona.numero_asiento,
                "Hora ingreso": persona.hora_ingreso,
                "Método": persona.metodo.value if persona.metodo else "",
                "Score": persona.score
            })
    contenido = io.BytesIO()
    with pd.ExcelWriter(contenido, engine="openpyxl") as writer:
        pd.DataFrame(filas).to_excel(
            writer, index=False, sheet_name="Asistencia", startrow=2
        )
        hoja = writer.sheets["Asistencia"]
        hoja["A1"] = f"Reporte de asistencia: {reporte.materia}"
        hoja["A2"] = f"Carrera: {reporte.carrera}"
        hoja["A1"].font = Font(bold=True, size=13)
        hoja["A2"].font = Font(bold=True, size=11)
    contenido.seek(0)
    return StreamingResponse(
        contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=reporte_examen_{id_examen}.xlsx"}
    )


@router.get("/examen/{id_examen}/pdf")
def exportar_reporte_asistencia_pdf(
    id_examen: int,
    id_aula: Optional[int] = None,
    filtro: str = "todos",
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user)
):
    reporte = _aplicar_filtro_reporte(
        generar_reporte_asistencia_examen(id_examen, id_aula, db, _),
        filtro
    )
    contenido = io.BytesIO()
    documento = SimpleDocTemplate(
        contenido,
        pagesize=landscape(letter),
        rightMargin=0.35 * inch,
        leftMargin=0.35 * inch,
        topMargin=0.35 * inch,
        bottomMargin=0.35 * inch
    )
    estilos = getSampleStyleSheet()
    etiqueta_filtro = FILTROS_REPORTE[_normalizar_filtro(filtro)]
    elementos = [
        Paragraph(f"Reporte de asistencia: {reporte.materia}", estilos["Title"]),
        Paragraph(f"Carrera: {reporte.carrera}", estilos["Heading3"]),
        Paragraph(
            f"Asistentes: {reporte.total_asistentes} | Ausentes: {reporte.total_ausentes}",
            estilos["Normal"]
        ),
        Paragraph(f"Mostrando: {etiqueta_filtro}", estilos["Normal"]),
        Spacer(1, 12)
    ]
    celda = ParagraphStyle("CeldaAsistencia", fontSize=8, leading=10, splitLongWords=True)
    filas = [["Estado", "CI", "Nombres", "Paterno", "Materno", "Bloque", "Aula", "Asiento", "Hora", "Método"]]
    for estado, personas in (("ASISTENTE", reporte.asistentes), ("AUSENTE", reporte.ausentes)):
        for persona in personas:
            valores = [
                estado,
                persona.ci,
                persona.nombres,
                persona.paterno, persona.materno,
                persona.bloque,
                persona.aula,
                str(persona.numero_asiento),
                str(persona.hora_ingreso or ""),
                persona.metodo.value if persona.metodo else ""
            ]
            filas.append([Paragraph(escape(str(v)) if v is not None else "", celda) for v in valores])
    # Porcentajes del espacio real del marco, ya descontados sus márgenes internos.
    tabla = Table(filas, colWidths=["9%", "9%", "13%", "11%", "11%", "12%", "13%", "7%", "8%", "7%"], repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2C59")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elementos.append(tabla)
    documento.build(elementos)
    contenido.seek(0)
    return StreamingResponse(
        contenido,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=reporte_examen_{id_examen}.pdf"}
    )

import io
import re
import unicodedata
from collections import Counter, defaultdict

from openpyxl import load_workbook
from sqlalchemy import text

from app.models.academico import Carrera, Examen, Inscripcion
from app.models.asignacion import Asignacion
from app.models.infraestructura import Asiento, Aula, Bloque, Piso
from app.models.marcacion import RegistroIngreso
from app.models.postulante import Postulante
from app.services.importacion_excel import ci_importacion


def clave(valor):
    s = unicodedata.normalize('NFKD', str(valor or '').upper().replace('"', ''))
    return re.sub(r'\s+', ' ', ''.join(c for c in s if not unicodedata.combining(c))).strip()


def filas_excel(datos, medicina):
    libro = load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
    requeridos = {'CARNET', 'CARRERA', 'PISO', 'AULA', 'NRO ASIENTO'}
    try:
        encontrados = 0
        for i, hoja in enumerate(libro):
            filas = enumerate(hoja.values, 1)
            for n, fila in filas:
                columnas = {clave(v): j for j, v in enumerate(fila) if v}
                if requeridos <= columnas.keys():
                    break
                if n >= 12:
                    break
            else:
                columnas = {}
            if not requeridos <= columnas.keys():
                if i == 0:  # portada/resumen
                    continue
                raise ValueError(f'{hoja.title}: faltan encabezados de distribución.')
            for n, fila in filas:
                def valor(k):
                    j = columnas.get(k)
                    return fila[j] if j is not None and j < len(fila) else None
                if not any(valor(k) for k in requeridos):
                    continue
                lugar = f'{hoja.title}, fila {n}'
                if not all(valor(k) for k in requeridos):
                    raise ValueError(f'{lugar}: faltan datos de la asignación.')
                carrera = clave(valor('CARRERA')).replace(' - MENCION DE ', ' - ')
                if (carrera == 'MEDICINA') != medicina:
                    raise ValueError(f'{lugar}: el archivo no corresponde al grupo seleccionado.')
                asiento = re.sub(r'^(\d+)\.0+$', r'\1', str(valor('NRO ASIENTO')).strip())
                if not asiento.isdecimal() or int(asiento) < 1:
                    raise ValueError(f'{lugar}: número de asiento inválido.')
                encontrados += 1
                carnet = re.sub(r'^(\d+)\.0+$', r'\1', str(valor('CARNET')).strip())
                yield lugar, carrera, ci_importacion(carnet), clave(valor('BLOQUE')), re.sub(r'^PISO\s*(\d+)$', r'PISO \1', clave(valor('PISO'))), clave(valor('AULA')), int(asiento)
        if not encontrados:
            raise ValueError('El archivo no contiene asignaciones.')
    finally:
        libro.close()


def planificar(db, gestion, archivos, seleccion, aplicar, usuario):
    filas = [fila for datos, medicina in archivos for fila in filas_excel(datos, medicina)]
    if aplicar:
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.execute(text('LOCK TABLE asignaciones IN SHARE ROW EXCLUSIVE MODE'))
    examenes = {e.id_examen: e for e in db.query(Examen).all()}
    carreras = {c.id_carrera: c.nombre for c in db.query(Carrera)}
    opciones = defaultdict(list)
    for e in examenes.values():
        if e.id_gestion == gestion:
            opciones[clave(carreras[e.id_carrera]).replace(' - MENCION DE ', ' - ')].append(e)
    conteos = Counter(r[1] for r in filas)
    grupos = []
    for nombre, total in conteos.items():
        grupos.append(dict(carrera=nombre, filas=total, examenes=[dict(id=e.id_examen, texto=f'{e.materia} · {e.fecha} {e.hora_inicio} (#{e.id_examen})') for e in opciones[nombre]]))
    if not seleccion and not aplicar:
        return {'grupos': grupos}
    if not seleccion or not set(seleccion) <= set(conteos) or any(
        seleccion[n] not in [e.id_examen for e in opciones[n]] for n in seleccion
    ):
        raise ValueError('Seleccione al menos una carrera del archivo y su examen de la gestión.')
    inscritos = defaultdict(list)
    for ident, carrera, ci in db.query(Inscripcion.id_inscripcion, Inscripcion.id_carrera, Postulante.ci).join(Postulante).filter(Inscripcion.id_gestion == gestion, Inscripcion.estado == 'HABILITADO'):
        inscritos[carrera, ci_importacion(ci)].append(ident)
    salas = defaultdict(list)
    for a, p, b in db.query(Aula, Piso, Bloque).select_from(Aula).join(Piso).join(Bloque).filter(Aula.activa, Piso.activo, Bloque.activo):
        salas[clave(p.nombre or f'PISO {p.numero}'), clave(a.nombre)].append((clave(b.nombre), a.id_aula))
    sillas = {(a.id_aula, a.numero_asiento): a.id_asiento for a in db.query(Asiento).filter(Asiento.habilitado)}
    propuestas = {}
    for lugar, nombre, ci, bloque, piso, aula, numero in filas:
        if nombre not in seleccion:
            continue
        e = examenes[seleccion[nombre]]
        ids = inscritos[e.id_carrera, ci]
        candidatos = [i for b, i in salas[piso, aula] if not bloque or b == bloque]
        if len(ids) != 1:
            raise ValueError(f'{lugar}: el carnet no tiene una inscripción habilitada única en {nombre}.')
        if len(candidatos) != 1:
            raise ValueError(f'{lugar}: aula inexistente o ambigua. Revise BLOQUE, PISO y AULA.')
        sala = candidatos[0]
        silla = sillas.get((sala, numero))
        if not silla or (e.id_examen, ids[0]) in propuestas:
            raise ValueError(f'{lugar}: asiento inexistente/deshabilitado o postulante repetido en el examen.')
        propuestas[e.id_examen, ids[0]] = (sala, silla)
    ocupados = defaultdict(list)
    actuales = {}
    for a in db.query(Asignacion):
        k = (a.id_examen, a.id_inscripcion)
        if k in propuestas:
            if k in actuales:
                raise ValueError('Hay asignaciones duplicadas en la base para una inscripción seleccionada.')
            actuales[k] = a
        elif a.id_asiento:
            ocupados[a.id_asiento].append(examenes[a.id_examen])
    con_ingreso = {i for i, in db.query(RegistroIngreso.id_asignacion).distinct()}
    nuevas = cambios = iguales = 0
    for k, (sala, silla) in propuestas.items():
        e = examenes[k[0]]
        if any(o.id_examen == e.id_examen or (o.fecha == e.fecha and o.hora_inicio < e.hora_fin and e.hora_inicio < o.hora_fin) for o in ocupados[silla]):
            raise ValueError(f'Asiento duplicado u ocupado durante el examen de {carreras[e.id_carrera]} ({e.fecha}).')
        ocupados[silla].append(e)
        a = actuales.get(k)
        if a is None:
            nuevas += 1
            if aplicar:
                db.add(Asignacion(id_examen=k[0], id_inscripcion=k[1], id_aula=sala, id_asiento=silla, asignado_por=usuario))
        elif (a.id_aula, a.id_asiento) != (sala, silla):
            if a.id_asignacion in con_ingreso:
                raise ValueError('Una asignación que cambiaría ya tiene registro de ingreso.')
            cambios += 1
            if aplicar:
                a.id_aula, a.id_asiento, a.asignado_por = sala, silla, usuario
        else:
            iguales += 1
    return dict(nuevas=nuevas, cambios=cambios, iguales=iguales)

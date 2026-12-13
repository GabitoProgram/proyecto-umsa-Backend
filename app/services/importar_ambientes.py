from io import BytesIO
import re

from openpyxl import load_workbook
from sqlalchemy import text

from app.models.infraestructura import Bloque, Piso, Aula, Asiento
from app.services.importar_asientos import clave


def leer_ambientes(datos):
    libro = load_workbook(BytesIO(datos), read_only=True, data_only=True)
    requeridos = ('BLOQUE', 'PISO', 'AULA', 'CAPACIDAD')
    ambientes = {}
    try:
        for hoja in libro:
            titulo = False
            columnas = None
            for n, fila in enumerate(hoja.values, 1):
                celdas = [clave(v) for v in fila]
                if 'NOMINA DE AMBIENTES' in celdas:
                    titulo = True
                    columnas = None
                    continue
                if not titulo:
                    continue
                if columnas is None:
                    if all(k in celdas for k in requeridos):
                        columnas = [celdas.index(k) for k in requeridos]
                    continue
                bloque, piso, aula, capacidad = (fila[i] if i < len(fila) else None for i in columnas)
                if not any(v is not None and str(v).strip() for v in (bloque, piso, aula, capacidad)):
                    break
                ubicacion = f'{hoja.title}, fila {n}'
                etiqueta = clave(piso)
                numero = {'PLANTA BAJA': 0, 'SUB SUELO': -1, 'SUBSUELO': -1, 'SOTANO': -2}.get(etiqueta)
                m = re.fullmatch(r'PISO\s*(\d{1,3})', etiqueta)
                if m:
                    numero = int(m[1])
                    etiqueta = f'PISO {numero}'
                cantidad = re.fullmatch(r'(\d+)(?:\.0+)?', str(capacidad).strip())
                if not clave(bloque) or not clave(aula) or numero is None or not cantidad or not 1 <= int(cantidad[1]) <= 10000:
                    raise ValueError(f'{ubicacion}: revise bloque, piso, aula y capacidad.')
                llave = (clave(bloque), numero, clave(aula))
                if llave in ambientes:
                    raise ValueError(f'{ubicacion}: el aula está repetida.')
                ambientes[llave] = (str(bloque).strip(), etiqueta, str(aula).strip(), int(cantidad[1]))
    finally:
        libro.close()
    if not ambientes:
        raise ValueError('No se encontró una tabla con datos titulada Nómina de ambientes.')
    return ambientes


def importar_ambientes(db, ambientes):
    db.execute(text("SET LOCAL lock_timeout = '5s'"))
    db.execute(text('LOCK TABLE bloques, pisos, aulas, asientos IN SHARE ROW EXCLUSIVE MODE'))
    bloques = {clave(b.nombre): b for b in db.query(Bloque)}
    pisos = {(p.id_bloque, p.numero): p for p in db.query(Piso)}
    aulas = {(a.id_piso, clave(a.nombre)): a for a in db.query(Aula)}
    asientos = {}
    for ident, numero in db.query(Asiento.id_aula, Asiento.numero_asiento):
        asientos.setdefault(ident, set()).add(numero)
    resultado = dict(aulas_nuevas=0, aulas_existentes=0, asientos_nuevos=0)
    for (b, numero, a), (nombre_bloque, etiqueta, nombre_aula, capacidad) in ambientes.items():
        bloque = bloques.get(b)
        if bloque is None:
            bloque = bloques[b] = Bloque(nombre=nombre_bloque)
            db.add(bloque)
            db.flush()
        k = (bloque.id_bloque, numero)
        piso = pisos.get(k)
        if piso is None:
            piso = pisos[k] = Piso(id_bloque=bloque.id_bloque, numero=numero, nombre=etiqueta)
            db.add(piso)
            db.flush()
        aula = aulas.get((piso.id_piso, a))
        if aula is None:
            aula = Aula(id_piso=piso.id_piso, nombre=nombre_aula, capacidad=capacidad)
            db.add(aula)
            db.flush()
            resultado['aulas_nuevas'] += 1
        else:
            if aula.capacidad != capacidad:
                raise ValueError(f'{nombre_bloque} / {etiqueta} / {nombre_aula}: capacidad existente {aula.capacidad}, Excel {capacidad}.')
            resultado['aulas_existentes'] += 1
        faltantes = set(range(1, capacidad + 1)) - asientos.get(aula.id_aula, set())
        db.add_all(Asiento(id_aula=aula.id_aula, numero_asiento=i, habilitado=True) for i in sorted(faltantes))
        resultado['asientos_nuevos'] += len(faltantes)
    return resultado

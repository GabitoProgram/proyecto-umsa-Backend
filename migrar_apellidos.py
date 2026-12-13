"""python migrar_apellidos.py archivo.xlsx [--aplicar]; fuente: hoja INSCRITOS."""
import argparse
import re
from openpyxl import load_workbook
from sqlalchemy import text
from app.core.database import engine


def migrar(archivo, aplicar):
    libro = load_workbook(archivo, read_only=True, data_only=True)
    fuente = {}
    try:
        filas = iter(libro['INSCRITOS'].values)
        cab = next(filas)
        indices = [cab.index(c) for c in ('CARNET', 'PATERNO', 'MATERNO')]
        for fila in filas:
            ci, p, m = (str(fila[i] or '').strip() for i in indices)
            ci = re.sub(r'^(\d+)\.0$', r'\1', ci)
            if ci and fuente.setdefault(ci, (p, m)) != (p, m):
                raise ValueError('Hay datos contradictorios para un carnet')
    finally:
        libro.close()
    with engine.begin() as db:
        if aplicar:
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            db.execute(text('LOCK TABLE postulantes IN ACCESS EXCLUSIVE MODE'))
        datos = []
        faltantes = distintos = 0
        for ident, ci, anterior in db.execute(text('SELECT id_postulante, ci, apellidos FROM postulantes')):
            if ci not in fuente:
                faltantes += 1
                continue
            p, m = fuente[ci]
            if ' '.join((p+' '+m).split()).casefold() != ' '.join(anterior.split()).casefold():
                distintos += 1
            datos.append(dict(i=ident, p=p, m=m))
        print('Por carnet:', len(datos), 'Faltantes:', faltantes, 'Apellidos divergentes:', distintos)
        if faltantes or distintos or not datos:
            raise ValueError('Cruce incompleto; migracion cancelada')
        if aplicar:
            db.execute(text('CREATE TABLE respaldo_postulantes_apellidos AS SELECT id_postulante, apellidos FROM postulantes'))
            db.execute(text('ALTER TABLE postulantes ADD COLUMN paterno varchar, ADD COLUMN materno varchar'))
            db.execute(text('UPDATE postulantes SET paterno=:p, materno=:m WHERE id_postulante=:i'), datos)
            db.execute(text('ALTER TABLE postulantes ALTER COLUMN paterno SET NOT NULL, ALTER COLUMN materno SET NOT NULL, DROP COLUMN apellidos'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('archivo')
    parser.add_argument('--aplicar', action='store_true')
    args = parser.parse_args()
    migrar(args.archivo, args.aplicar)

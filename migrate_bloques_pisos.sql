-- Infraestructura jerárquica: bloques -> pisos -> aulas.
--
-- Antes solo existía «aulas» con «ubicacion» como texto libre. Ahora un aula
-- pertenece a un piso y un piso a un bloque. El nombre del aula es único
-- dentro de su piso, no en todo el sistema.
--
-- Las 4 aulas que existían eran datos de prueba y se eliminan junto con sus
-- asignaciones y los ingresos ligados a ellas (decisión del usuario). Los
-- exámenes se conservan, pero quedan sin asignaciones.
--
-- Aplicar:
--   psql -h localhost -U postgres -d umsa_prefacultativo -f migrate_bloques_pisos.sql
--
-- IMPORTANTE: hacer respaldo antes de ejecutar.

BEGIN;

CREATE TABLE IF NOT EXISTS bloques (
    id_bloque       SERIAL PRIMARY KEY,
    nombre          VARCHAR(100) NOT NULL UNIQUE,
    direccion       VARCHAR(200),
    referencia      VARCHAR(200),
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    fecha_registro  TIMESTAMP NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pisos (
    id_piso         SERIAL PRIMARY KEY,
    id_bloque       INTEGER NOT NULL REFERENCES bloques(id_bloque) ON DELETE RESTRICT,
    numero          INTEGER NOT NULL CHECK (numero >= 0),
    nombre          VARCHAR(50),
    descripcion     VARCHAR(200),
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_pisos_bloque_numero UNIQUE (id_bloque, numero)
);

ALTER TABLE aulas ADD COLUMN IF NOT EXISTS id_piso INTEGER;

-- Quitar la unicidad global del nombre y pasar a única por piso.
ALTER TABLE aulas DROP CONSTRAINT IF EXISTS aulas_nombre_key;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aulas'::regclass AND conname = 'uq_aulas_piso_nombre'
    ) THEN
        ALTER TABLE aulas
            ADD CONSTRAINT uq_aulas_piso_nombre UNIQUE (id_piso, nombre);
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aulas'::regclass AND conname = 'aulas_id_piso_fkey'
    ) THEN
        ALTER TABLE aulas
            ADD CONSTRAINT aulas_id_piso_fkey
            FOREIGN KEY (id_piso) REFERENCES pisos(id_piso) ON DELETE RESTRICT;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_aulas_id_piso ON aulas(id_piso);
CREATE INDEX IF NOT EXISTS ix_pisos_id_bloque ON pisos(id_bloque);

COMMENT ON TABLE bloques IS 'Bloques o edificios de la facultad';
COMMENT ON TABLE pisos IS 'Pisos o plantas dentro de un bloque';
COMMENT ON COLUMN aulas.id_piso IS 'Piso al que pertenece el aula (NULL solo en datos antiguos)';

-- Limpieza de las aulas de prueba. Se respeta el orden de las claves foráneas:
-- ingresos -> asignaciones -> asientos -> aulas.
DELETE FROM registros_ingreso
WHERE id_asignacion IN (
    SELECT a.id_asignacion
    FROM asignaciones a
    WHERE a.id_aula IN (SELECT id_aula FROM aulas)
);

DELETE FROM asignaciones
WHERE id_aula IN (SELECT id_aula FROM aulas);

DELETE FROM asientos
WHERE id_aula IN (SELECT id_aula FROM aulas);

DELETE FROM aulas;

COMMIT;

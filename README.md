# Backend UMSA

API del sistema de control de acceso prefacultativo UMSA. Está construido
con FastAPI, SQLAlchemy y PostgreSQL.

El backend centraliza usuarios, postulantes, inscripciones, exámenes,
asignaciones, biometría, marcaciones, reportes y auditoría. Las estaciones
de escritorio se conectan por red a esta API.

## Requisitos

- Windows 10/11 o Linux.
- Python 3.11 recomendado para este proyecto.
- PostgreSQL 14 o superior.
- Git.
- Microsoft Visual C++ Build Tools en Windows si se instala `insightface`
  u otras dependencias nativas.

Python 3.13 puede funcionar para parte de la API, pero Python 3.11 es la
opción recomendada por la compatibilidad de `insightface`, `onnxruntime` y
otras dependencias biométricas.

## Crear la base de datos

Con PostgreSQL instalado, crea la base vacía:

**PowerShell**

```powershell
psql -U postgres
```

**Git Bash**

```bash
psql -U postgres
```

En la consola de PostgreSQL:

```sql
CREATE DATABASE umsa_prefacultativo;
\q
```

Si la base ya existe, no es necesario crearla nuevamente.

## Configurar el entorno

Desde la carpeta del backend:

**PowerShell**

```powershell
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**Git Bash**

```bash
py -3.11 -m venv venv
source venv/Scripts/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Configurar `.env`

Copia el archivo de ejemplo usando el comando de tu terminal.

**PowerShell**

```powershell
Copy-Item .env.example .env
```

**Git Bash**

```bash
cp .env.example .env
```

Edita `.env` y reemplaza **todos** los valores de ejemplo. El backend se
negará a arrancar si `SECRET_KEY` o `APP_CLIENT_KEY` siguen con un valor de
ejemplo o si tienen menos de 32 caracteres.

Para generar claves nuevas (con el entorno virtual activo):

**PowerShell**

```powershell
python app/generar_claves.py
```

**Git Bash**

```bash
python app/generar_claves.py
```

El script imprime dos líneas, `SECRET_KEY` y `APP_CLIENT_KEY`. Pégalas en
`.env`:

```dotenv
DATABASE_URL=postgresql://postgres:TU_CONTRASEÑA@localhost:5432/umsa_prefacultativo
SECRET_KEY=CAMBIA_ESTO_POR_LA_CLAVE_GENERADA
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=720
APP_CLIENT_KEY=CAMBIA_ESTO_POR_LA_CLAVE_COMPARTIDA
```

Si la contraseña de PostgreSQL contiene caracteres especiales como `@`, `:`,
`/` o `#`, debes codificarlos para URL o usar una contraseña sin esos
caracteres.

No subas `.env` a Git. La misma `APP_CLIENT_KEY` debe configurarse en el
frontend.

## Inicializar y migrar la base de datos

Primero crea las tablas y tipos ENUM de SQLAlchemy:

**PowerShell**

```powershell
python init_db.py
```

**Git Bash**

```bash
python init_db.py
```

Después aplica las migraciones SQL. Actualmente hay **5 archivos** y deben
ejecutarse en este orden:

| Orden | Archivo | Contenido |
| --- | --- | --- |
| 1 | `migrate_postulantes_contacto.sql` | Agrega `correo` y `direccion` a postulantes. |
| 2 | `migrate_marcacion_sin_asiento.sql` | Permite registrar ingresos sin asignación de asiento. |
| 3 | `migrate_remove_stations.sql` | Elimina la tabla `estaciones` y ajusta la habilitación de rostros y huellas. |
| 4 | `migrate_bloques_pisos.sql` | Crea bloques y pisos, y relaciona las aulas con un piso. |
| 5 | `migrate_indices_rendimiento.sql` | Crea índices para acelerar marcación, contadores y reportes. |

**PowerShell**

```powershell
psql -U postgres -d umsa_prefacultativo -f migrate_postulantes_contacto.sql
psql -U postgres -d umsa_prefacultativo -f migrate_marcacion_sin_asiento.sql
psql -U postgres -d umsa_prefacultativo -f migrate_remove_stations.sql
psql -U postgres -d umsa_prefacultativo -f migrate_bloques_pisos.sql
psql -U postgres -d umsa_prefacultativo -f migrate_indices_rendimiento.sql
```

**Git Bash**

```bash
psql -U postgres -d umsa_prefacultativo -f migrate_postulantes_contacto.sql
psql -U postgres -d umsa_prefacultativo -f migrate_marcacion_sin_asiento.sql
psql -U postgres -d umsa_prefacultativo -f migrate_remove_stations.sql
psql -U postgres -d umsa_prefacultativo -f migrate_bloques_pisos.sql
psql -U postgres -d umsa_prefacultativo -f migrate_indices_rendimiento.sql
```

Si `psql` no está en el PATH de Windows, usa su ruta completa, por ejemplo:

**PowerShell**

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -d umsa_prefacultativo -f migrate_postulantes_contacto.sql
```

**Git Bash**

```bash
"/c/Program Files/PostgreSQL/17/bin/psql.exe" -U postgres -d umsa_prefacultativo -f migrate_postulantes_contacto.sql
```

> **Importante:** haz un respaldo de la base antes de ejecutar
> `migrate_bloques_pisos.sql`. Esa migración elimina las aulas existentes y
> sus asignaciones, asientos e ingresos asociados. No la vuelvas a ejecutar
> sobre una base que ya tenga aulas reales.

Las demás migraciones usan `IF NOT EXISTS` o comprobaciones equivalentes y
pueden ejecutarse nuevamente con revisión. Aun así, revisa siempre la salida
de `psql` antes de continuar.

## Crear el usuario inicial

Opcionalmente define una contraseña inicial.

**PowerShell**

```powershell
$env:ADMIN_INITIAL_PASSWORD="CambiaEstaClavePorUnaSegura"
python seed.py
```

**Git Bash**

```bash
export ADMIN_INITIAL_PASSWORD="CambiaEstaClavePorUnaSegura"
python seed.py
```

Si no defines `ADMIN_INITIAL_PASSWORD`, el script genera una contraseña
aleatoria y la muestra una sola vez en la consola.

El usuario creado es:

```text
Usuario: admin
Rol: SUPER_ADMIN
```

Cambia la contraseña después del primer inicio de sesión.

## Ejecutar la API

Con el entorno virtual activo:

**PowerShell**

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

**Git Bash**

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

También puedes usar `iniciar_backend.bat`.

URLs útiles:

- Salud: `http://127.0.0.1:8000/health`
- Documentación: `http://127.0.0.1:8000/docs`
- API: `http://127.0.0.1:8000/api/v1`

Si el puerto 8000 está ocupado:

**PowerShell**

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001
```

**Git Bash**

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001
```

En ese caso también debes cambiar `API_BASE_URL` en el frontend.

## Endpoints principales

| Método | Ruta | Uso |
| --- | --- | --- |
| GET | `/health` | Comprobar que la API responde. |
| GET | `/api/v1/examenes/activos-ahora` | Exámenes activos, con materia, carrera y cierre. |
| GET | `/api/v1/examenes/contadores-hoy` | Contadores generales y por carrera del día. |
| GET | `/api/v1/marcaciones/plantillas-examen/version` | Versión/hash del conjunto de plantillas. |
| GET | `/api/v1/marcaciones/plantillas-examen` | Plantillas de huellas para las estaciones. |
| POST | `/api/v1/marcaciones/verificar-huella` | Registrar una marcación por huella ya comparada en la estación. |
| POST | `/api/v1/marcaciones/verificar-rostro` | Verificar y registrar una marcación por rostro. |
| POST | `/api/v1/marcaciones/identificar-rostro` | Reconocimiento facial 1:N desde una estación. |
| GET | `/api/v1/reportes/examen/{id_examen}/pdf` | Reporte PDF de asistencia. |

Los endpoints de estación requieren la cabecera `X-App-Key`. Los endpoints
administrativos requieren un token JWT.

### Plantillas de huellas y caché de estación

`/api/v1/marcaciones/plantillas-examen` devuelve las huellas habilitadas de
los exámenes activos del día. La respuesta incluye:

- `version`: hash que cambia cuando cambian las plantillas, inscripciones o
  exámenes relevantes.
- `candidatos`: plantillas en base64, listas para que la estación compare
  localmente.
- `sin_habilitar`: postulantes con huellas registradas pero no habilitadas.

La respuesta se comprime automáticamente con gzip. Las estaciones pueden
consultar primero `/plantillas-examen/version`; si la versión coincide con su
caché local, no descargan las plantillas nuevamente.

La comparación 1:N de huellas se hace en la estación con la SDK del lector.
El backend solo registra el ingreso cuando la estación informa una
coincidencia. El reconocimiento facial 1:N sí se procesa en el servidor.

## Lector ZKTeco ZK9500

La API no controla directamente el lector; el frontend usa la SDK local de
ZKTeco para capturar y comparar huellas. La máquina que tenga conectado el
lector necesita la SDK correspondiente y su DLL (`zkfp.dll` o equivalente)
en una ruta que el proyecto pueda encontrar.

La captura biométrica también requiere que las huellas estén registradas y
habilitadas para el examen correspondiente.

## Rendimiento y despliegue

- El backend usa un pool de 20 conexiones con hasta 20 de desbordamiento para
  atender las peticiones concurrentes de las estaciones.
- Los contadores tienen una caché corta para que todas las estaciones
  compartan el mismo cálculo.
- La versión de plantillas también se cachea unos segundos para evitar
  recalcular el hash en cada consulta.
- Para varias estaciones, conviene iniciar las aplicaciones y descargar las
  plantillas antes de la hora de ingreso, de forma escalonada.
- Antes de un despliegue grande se recomienda hacer una prueba de carga con
  la cantidad real de estaciones y postulantes.

## Pruebas

Instala las dependencias de desarrollo:

**PowerShell**

```powershell
pip install -r requirements-dev.txt
pytest -q
```

**Git Bash**

```bash
pip install -r requirements-dev.txt
pytest -q
```

Al cierre de esta versión: `8 passed`.

## Problemas frecuentes

### Error de conexión a PostgreSQL

Comprueba que el servicio de PostgreSQL esté iniciado, que la base exista y
que `DATABASE_URL` tenga usuario, contraseña, host, puerto y base correctos.

### Claves inválidas al iniciar

Genera claves nuevas de al menos 32 caracteres para `SECRET_KEY` y
`APP_CLIENT_KEY`. No uses los valores de `.env.example`.

### Error al aplicar `migrate_bloques_pisos.sql`

Esa migración elimina aulas y datos asociados. Si necesitas conservarlos,
restaura el respaldo y revisa la migración antes de ejecutarla nuevamente.

### El backend inicia, pero no funciona la biometría

La API puede iniciar aunque algunas dependencias nativas de reconocimiento
facial o la SDK del lector no estén disponibles. Revisa la instalación de
`insightface`, `onnxruntime`, Visual C++ Build Tools y la SDK de ZKTeco.

### Las estaciones siguen viendo huellas antiguas

Comprueba que el frontend esté consultando
`/api/v1/marcaciones/plantillas-examen/version` y que pueda escribir en su
caché local. Si la versión cambió, la estación debe descargar la respuesta
completa y reemplazar el caché.

## Seguridad

Nunca publiques:

- `.env`.
- Contraseñas de PostgreSQL.
- `SECRET_KEY`.
- `APP_CLIENT_KEY`.
- Plantillas biométricas.
- Archivos de datos reales.

# Arquitectura

Arquitectura hexagonal en cuatro capas. Las dependencias siempre apuntan hacia dentro: el dominio no conoce
ninguna otra capa y los casos de uso solo conocen contratos (`Protocol`), nunca un almacén concreto.

```mermaid
flowchart LR
    subgraph Clientes
        web["web/ — personal, portal del socio y quiosco<br/>(HTML + JS sin compilar)"]
        cli["CLI — python -m biblioteca.api"]
    end
    subgraph biblioteca
        api["api/ — FastAPI<br/>rutas, esquemas, auth, auditoría"]
        avisos["avisos/ — proceso de avisos<br/>barrido y reparto"]
        app["aplicacion/ — casos de uso<br/>Biblioteca y servicios"]
        dom["dominio/ — entidades,<br/>objetos de valor y reglas"]
        infra["infraestructura/ — SQLAlchemy Core,<br/>memoria, SMTP, Web Push, MARC"]
    end
    db[("PostgreSQL / SQLite")]
    web -->|HTTP JSON| api
    cli --> app
    api --> app
    avisos --> app
    app --> dom
    infra -.->|cumple los puertos de| app
    infra --> db
```

| Capa | Responsabilidad | Depende de |
|---|---|---|
| `dominio/` | Entidades (`Obra`, `Ejemplar`, `Socio`, `Prestamo`…), objetos de valor inmutables, validaciones y reglas propias de cada clase | nada |
| `aplicacion/` | Casos de uso (`Biblioteca`, `ServicioCuentas`, `ServicioAvisos`, `ServicioPrivacidad`…) y los contratos del almacén (`puertos.py`: repositorios y unidad de trabajo) | dominio |
| `infraestructura/` | Implementaciones de los contratos: SQLAlchemy 2.0 Core con mapa de identidad, almacén en memoria, canales SMTP y Web Push, lector MARC 21 y fuentes ISBN | aplicación, dominio |
| `api/` | Transporte HTTP: rutas FastAPI, esquemas Pydantic, JWT y argon2, errores RFC 9457, límites de peticiones, auditoría y ficheros de `biblioteca/web/` | aplicación, dominio |
| `avisos/` | Proceso aparte que barre el estado y reparte avisos por email y push con reintentos | aplicación, infraestructura |

`tests/test_capas.py` comprueba que ninguna capa importa a otra de fuera.

## Estructura

```
.
├── src/biblioteca/
│   ├── dominio/            # Entidades, objetos de valor, validaciones y reglas
│   ├── aplicacion/         # Casos de uso y contratos (puertos.py)
│   ├── infraestructura/    # sql/ (tablas, repositorios, unidad de trabajo), memoria, canales, importación
│   ├── api/                # FastAPI: app.py, rutas/, esquemas/, seguridad, auditoría, CLI (__main__.py)
│   ├── avisos/             # Proceso de avisos (python -m biblioteca.avisos)
│   ├── migraciones/        # Alembic (0001…0013)
│   └── web/
│       ├── comun/          # Cliente de la API, formatos, DOM seguro, estilos y service worker común
│       ├── app/            # Vista del personal: mostrador (con cola sin conexión), catálogo, socios, gestión
│       ├── mi/             # Portal del socio (PWA con notificaciones push)
│       └── quiosco/        # Catálogo público con copia local para buscar sin servidor
├── docker/                 # Postgres (rol mínimo), Caddy (HTTPS) y copias de seguridad
├── tests/                  # Pytest: dominio, repositorios, API, migraciones y navegador (Playwright)
├── docs/                   # Documentación
├── compose.yaml · Dockerfile · alembic.ini · pyproject.toml · uv.lock
└── .github/                # CI (GitHub Actions) y Dependabot
```

## Base de datos

```bash
# La URL se lee de DATABASE_URL; sin ella, sqlite:///biblioteca.db en la carpeta actual.
alembic upgrade head                              # crea o pone al día el esquema
alembic current                                   # versión aplicada
alembic revision --autogenerate -m "cambio"       # tras tocar tablas.py: propone la migración (revísala)
alembic upgrade head --sql                        # solo muestra el SQL, sin tocar nada
```

> **Cuidado**: `alembic downgrade base` borra todas las tablas y sus datos. Haz antes una copia
> del fichero `.db` (o `pg_dump` en Postgres) y prueba con `--sql` qué va a ejecutar.

En código: `Biblioteca(nombre, municipio, uow=UnidadDeTrabajoSql(crear_motor()))`.

- **Dinero en céntimos enteros** (`2050` = 20,50 €): exacto en SQLite y Postgres; el dominio sigue con `Decimal`.
- **La base de datos también vigila**: un préstamo abierto por copia (índice único parcial), un aviso por copia,
  un socio una vez por cola, un documento por socio, ISBN/EAN únicos, importes y estados válidos (CHECK).
- **Nada se borra a mano**: bajas lógicas; las claves foráneas impiden borrar lo que tiene historia. Solo los
  plazos de conservación anonimizan o borran datos (ver [privacidad.md](privacidad.md)).
- **Transacción por operación** y **mapa de identidad** (una fila, un objeto); los cambios en objetos ya
  guardados se detectan y se escriben al confirmar.

> **Windows**: `zoneinfo` no encuentra `Europe/Madrid` sin el paquete `tzdata`
> (`ZoneInfoNotFoundError`). Va en las dependencias de `pyproject.toml`.

## Validaciones comunes

`biblioteca/dominio/validaciones.py` reúne las comprobaciones comunes del dominio.
Cada función valida, devuelve el valor (normalizado) y lanza `TypeError` (tipo) o `ValueError` (valor):

| Función | Comprueba |
|---|---|
| `validar_tipo(valor, tipo, campo)` | `isinstance`; un `bool` nunca pasa por `int` |
| `validar_texto(valor, campo)` | `str` no vacío; devuelve el texto recortado |
| `validar_entero(valor, campo, minimo, maximo)` | `int` (no `bool`) dentro del rango |
| `validar_decimal(valor, campo, minimo, maximo)` | `Decimal` (no `float`) dentro del rango |
| `validar_rango(valor, campo, minimo, maximo)` | Límites inclusivos; `None` = sin límite |
| `validar_fecha(valor, campo)` | `date` sin hora (rechaza `datetime`) |
| `validar_opcional(valor, validador, ...)` | `None` o lo que acepte el validador indicado |
| `validar_patron(valor, patron, campo, formato)` | Texto que cumple una expresión regular (CP, email, teléfono...) |
| `validar_email(valor, campo, maximo)` | Forma `nombre@dominio.ext`; devuelve el email en minúsculas (contacto y cuentas) |
| `validar_coleccion(valores, tipo, campo)` | Iterable de elementos de un tipo; devuelve tupla |

Uso típico en una propiedad: `self._titulo = validar_texto(valor, "El título")`.
Las reglas de un solo caso (p. ej. "el pago debe ser mayor que 0") siguen en su clase.

## Fechas y zona horaria

- La biblioteca opera en un sitio fijo: "hoy" se calcula en **Europe/Madrid** (`utilidades.ZONA_HORARIA`),
  no con el reloj del servidor (normalmente UTC). Entre las 00:00 y la 01:00 (02:00 en verano) de Madrid,
  un servidor en UTC seguiría en el día anterior.
- Un solo punto lee el reloj: `utilidades.ahora_utc()`. `hoy()` lo convierte a fecha de Madrid y
  `fecha_o_hoy(None)` lo usa como valor por defecto. Las pruebas sustituyen `ahora_utc` para fijar la hora.
- `fecha_local(instante)` convierte cualquier `datetime` con zona al día de Madrid; uno sin zona se rechaza.

## Decisiones de diseño

- **Obra y ejemplar separados**: lo que es la obra se escribe una vez; cada copia tiene su estado, su sitio y su valor.
- **Repositorios y unidad de trabajo**: la Biblioteca recibe el almacén (`uow=`) y le pide los datos por contratos
  (`Protocol`). Cada operación va en `with self._uow:`: se confirma entera o se deshace entera. El mismo dominio
  funciona en memoria (pruebas rápidas), SQLite y Postgres cambiando solo la unidad de trabajo que se le pasa.
- **Ids asignados por el repositorio** al guardar (`EntidadConId`): una obra o un socio sin guardar tienen `id = None`
  y el socio no tiene número de carnet hasta inscribirse.
- **La Biblioteca es la única que decide qué está prestado o apartado**: ejemplar, préstamo y aviso no pueden contradecirse.
- **Objetos de valor inmutables** (`Isbn`, `Documento`, `Contacto`, `Direccion`, `Contribucion`, `Pago`):
  `dataclass(frozen=True)` validados en `__post_init__`. Para cambiar el email de un socio se le asigna otro `Contacto`.
  Las entidades (`Obra`, `Ejemplar`, `Socio`...) validan en sus propiedades.
- **El tipo de socio se calcula con la edad** a la fecha de la operación: nunca queda desactualizado.
- **La suspensión vence sola** pasada su fecha; la **baja** es irreversible y conserva el histórico.
- **Un ejemplar no mejora al devolverlo** (nuevo → bueno → desgastado → dañado).
- **Dinero con `Decimal`**, redondeado a céntimos. **Fechas como parámetro** (`None` = hoy en Madrid).
- **Atomicidad**: cada operación valida todo antes de modificar nada (altas por lotes incluidas).
- **Avisos en vez de turno perdido**: las clases no notifican; `avisos_de(socio)` devuelve los avisos y la UI decide
  cómo mostrarlos. `liberar_avisos_caducados()` está pensado para una tarea diaria.
- **Mismo ISBN (o ISSN y número, o EAN) = misma obra**: se añaden ejemplares, no otra ficha.
- **Errores con significado**: `NoEncontrado`, `ReglaIncumplida` y `Duplicado` heredan de `ValueError`; la API elige
  el código HTTP por el tipo de error, nunca leyendo el mensaje.
- **Edición atómica** (`Editable.editar`): cada clase declara qué campos se corrigen sueltos; la identidad (ISBN,
  código de barras, documento) y lo que tiene reglas (estado, multas) no está en la lista. Si un valor falla, no cambia ninguno.
- **Deshacer un alta quita el id** al objeto: tras un error, se puede volver a guardar.
- **Avisos con bandeja de salida**: la `Biblioteca` no
  envía nada; un barrido lee el estado y apunta cada aviso con una clave única por aviso y canal (no se repite
  aunque se barra dos veces) y el repartidor lo entrega, comprobando antes que siga teniendo sentido (si ya lo
  devolvió, se descarta) y reintentando a 1, 5, 30 y 120 minutos. El código de acceso sale al momento y el
  registro no lo guarda. Canales tras el puerto `CanalAviso`: email (SMTP) y Web Push; otro canal (p. ej. la API
  oficial de WhatsApp) es un adaptador más.

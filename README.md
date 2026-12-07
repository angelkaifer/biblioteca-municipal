# Proyecto 1 · Biblioteca municipal con préstamos

Paquete `biblioteca/` con el modelo de datos completo: **obras** (qué es) separadas de sus
**ejemplares** (cada copia física), **socios** con datos reales, préstamos, lista de espera con
avisos, pagos con recibo e informes, guardado en una **base de datos** (SQLite o Postgres) con
SQLAlchemy 2.0 y migraciones de Alembic, y servido por una **API HTTP con FastAPI** (cuentas con
roles, JWT y argon2), con una **interfaz web** para el personal (`/app/`), un **portal del socio**
para el móvil (`/mi/`) y un **quiosco** de consulta pública (`/quiosco/`). `main.py` es una demo de consola y la única capa que imprime.

Presentación visual del modelo (mapa de clases, fichas y glosario):
https://claude.ai/artifact/PYS4kxpXoTU6B2wEdMCE92

```
bibliotecaMunicipal/
├── main.py                   # Demo sobre SQLite: única capa que imprime
├── alembic.ini               # Configuración de Alembic (la URL sale de DATABASE_URL)
├── .env.example              # Variables de entorno de ejemplo (sin secretos reales)
├── migraciones/              # Migraciones del esquema (0001 esquema inicial, 0002 cuentas, 0003 secciones)
├── requirements.txt          # tzdata, SQLAlchemy, Alembic, FastAPI, uvicorn, PyJWT, pwdlib[argon2]
├── requirements-dev.txt      # requirements.txt + pytest + httpx (+ Playwright opcional)
├── web/                      # Interfaz: HTML + CSS + JavaScript sin compilar, cliente de la API
│   ├── comun/                # api.js (fetch + token + errores), formato.js (fechas, euros, DOM seguro), signatura.js, estilos.css
│   ├── app/                  # Personal: index.html, app.js (sesión y router #/…), ui.js, pantallas/
│   │   └── pantallas/        # mostrador, catalogo, secciones, socios, avisos, mensajes, informes (+ comunes.js)
│   │   sin-conexion.js / sw.js  # cola del mostrador sin conexión y aplicación guardada en el navegador
│   ├── quiosco/catalogo-local.js  # copia local del catálogo (IndexedDB) para buscar sin servidor
│   └── quiosco/              # Catálogo público: búsqueda con filtros, novedades, ficha, letra grande, inactividad
├── biblioteca/
│   ├── __init__.py               # API pública: from biblioteca import Biblioteca, Libro, Socio...
│   ├── dominio/                  # Entidades y reglas propias. No importa nada de las otras capas
│   │   ├── validaciones.py       # Validaciones comunes (tipo, texto, rango, fecha, patrón, opcional...)
│   │   ├── utilidades.py         # Dinero (Decimal, €), zona horaria Madrid y "hoy"
│   │   ├── entidad.py            # EntidadConId (id del repositorio) y Editable (edición atómica)
│   │   ├── errores.py            # NoEncontrado, ReglaIncumplida, Duplicado (subclases de ValueError)
│   │   ├── cuentas.py            # Cuenta de acceso (email, hash, rol, versión de sesión), Rol y CodigoAcceso
│   │   ├── condiciones.py        # Condiciones del socio, PoliticaSocio y PoliticaPorTipo
│   │   ├── fidelidad.py          # Plan de fidelidad: niveles, puntos, puntuación y PoliticaFidelidad
│   │   ├── actividades.py        # Actividad, Inscripcion (plaza, espera, baja, asistencia) y Valoracion
│   │   ├── temporadas.py         # Temporada, Ruta, Reto (TipoReto), PremioRuta, avance de los retos y Sello
│   │   ├── privacidad.py         # AjustesPrivacidad: plazos de conservación y texto informativo (RGPD)
│   │   ├── limites.py            # Longitudes máximas de los textos (dominio y tablas)
│   │   ├── identificadores.py    # Isbn, Issn, Ean, Documento (DNI/NIE) con dígito de control
│   │   ├── contacto.py           # Direccion y Contacto (objetos de valor)
│   │   ├── obras.py              # Obra (ABC): Libro, Revista, Audiovisual; Contribucion, RolAutoria
│   │   ├── secciones.py          # Seccion: zona de la biblioteca (código del tejuelo, planta, lugar)
│   │   ├── ejemplares.py         # Ejemplar (copia física: sección + signatura) y EstadoFisico
│   │   ├── socios.py             # Socio (anonimizable), Tutor, TipoSocio (por edad), EstadoSocio
│   │   ├── pagos.py              # Pago: recibo de una multa
│   │   ├── prestamos.py          # Prestamo de un ejemplar a un socio
│   │   ├── reservas.py           # AvisoReserva: copia apartada pendiente de decisión
│   │   ├── notificaciones.py     # Avisos al socio: Notificacion, PlantillaAviso, AjustesAvisos, SuscripcionPush
│   │   └── historico.py          # Historico: inmutable, iterable, ordenable por retraso
│   ├── aplicacion/               # Casos de uso. Depende del dominio y de los contratos
│   │   ├── puertos.py            # Contratos (Protocol): 16 repositorios y UnidadDeTrabajo
│   │   ├── servicio.py           # Biblioteca: reglas de negocio sobre el almacén que recibe
│   │   ├── cuentas.py            # ServicioCuentas: alta, autenticación, contraseñas, códigos de acceso (Cifrador inyectado)
│   │   ├── avisos.py             # ServicioAvisos: barrido, reparto con reintentos, código por email, plantillas (CanalAviso)
│   │   ├── actividades.py        # ServicioActividades: programación, inscripciones, asistencia con puntos, valoraciones
│   │   ├── temporadas.py         # ServicioTemporadas y revisar_ruta (premios y sello al cumplir retos, en la misma transacción)
│   │   ├── privacidad.py         # ServicioPrivacidad: exportar, anonimizar y aplicar los plazos una vez al día
│   │   ├── comprobaciones.py     # Comprobaciones comunes de los servicios (socio registrado)
│   │   ├── paginacion.py         # Pagina y límites (máx. 100 por página)
│   │   ├── datos_demo.py         # Datos de ejemplo con fechas relativas a hoy (solo en base vacía, sin cuentas)
│   │   └── informes.py           # Informes como funciones puras: datos ordenados y texto
│   ├── infraestructura/          # Almacenes que cumplen los contratos
│   │   ├── memoria.py            # UnidadDeTrabajoEnMemoria (pruebas rápidas)
│   │   ├── canales.py            # Envío de avisos: SMTP, Web Push (VAPID), consola y memoria
│   │   └── sql/                  # Base de datos con SQLAlchemy 2.0 (Core)
│   │       ├── tablas.py         # Las 26 tablas: claves, CHECK e índices
│   │       ├── traductores.py    # Fila <-> objeto del dominio (dinero en céntimos)
│   │       ├── repositorios.py   # Los 15 repositorios sobre SQL (con paginación LIMIT/OFFSET)
│   │       ├── unidad.py         # UnidadDeTrabajoSql: transacción + mapa de identidad
│   │       ├── cerrojo.py        # Cerrojo entre procesos (advisory lock de Postgres)
│   │       └── conexion.py       # crear_motor() y DATABASE_URL
│   ├── avisos/                   # Proceso de avisos: python -m biblioteca.avisos trabajar | una-vez | prueba | claves-push
│   └── api/                      # Transporte HTTP (FastAPI). Nadie de dentro lo importa
│       ├── app.py                # create_app(): rutas, errores, CORS, objetos compartidos
│       ├── __main__.py           # python -m biblioteca.api crear-personal / restablecer-contrasena
│       ├── ajustes.py            # Configuración por variables de entorno (pydantic-settings)
│       ├── dependencias.py       # Unidad de trabajo por petición, cuenta actual, roles
│       ├── seguridad.py          # argon2 (pwdlib) y JWT (PyJWT)
│       ├── errores.py            # Errores -> Problem Details (RFC 9457) con "codigo"
│       ├── limitador.py          # Límite de peticiones del catálogo público e intentos de entrar
│       ├── web.py                # Sirve web/ (/app, /mi, /quiosco, /comun), raíz -> /app/, cabeceras de seguridad
│       ├── esquemas/             # Pydantic: …Crear, …Cambios, …Salida
│       └── rutas/                # auth, obras, secciones, ejemplares, socios, operacion, informes
└── tests/
    ├── conftest.py / fabricas.py          # Escenario común y fábricas de datos válidos
    ├── test_identificadores_contacto.py
    ├── test_obras_ejemplares.py
    ├── test_secciones.py
    ├── test_socios.py
    ├── test_prestamos.py
    ├── test_devoluciones_pagos.py
    ├── test_reservas.py
    ├── test_repositorios.py           # Contrato de repositorios y unidad de trabajo (memoria y SQLite)
    ├── test_base_de_datos.py          # Migración, persistencia y reglas que vigila el esquema
    ├── test_renovar_historico_informes.py
    ├── test_gestion.py                # Edición atómica, bajas, suspensiones, situación, páginas
    ├── test_cuentas.py                # Alta, autenticación, códigos de acceso y cierre de sesiones
    ├── test_condiciones.py            # PoliticaSocio: límites, renovar y días para recoger
    ├── test_capas.py                  # Cada capa solo importa las de dentro
    ├── test_validaciones.py           # Validaciones comunes y zona horaria
    ├── apoyo.py                       # "Hoy" fijo, ajustes de prueba y comprobación de errores HTTP
    ├── api/                           # API con TestClient sobre SQLite en memoria
    │   ├── conftest.py                # App con datos y cuentas
    │   └── test_api_*.py              # Sesión, catálogo, socios, operación, portal, arranque, web
    └── navegador/                     # Prueba de humo en un navegador real (Playwright; se salta si no está)
        ├── escenario.py               # Datos de ejemplo: retraso, deudas, copia apartada
        ├── pasos.py                   # Capturas y entrar como personal
        ├── test_humo.py               # Prestar y devolver, reglas, pantallas de gestión y quiosco
        └── test_portal.py             # Portal del socio en móvil: activar, renovar, renunciar, reservar
```

Dependencias hacia dentro: `api -> aplicacion -> dominio` e `infraestructura -> aplicacion -> dominio`. El dominio no conoce
ninguna otra capa; la Biblioteca solo conoce los contratos de `puertos.py`, nunca un almacén concreto.
Presentación visual de la arquitectura: https://claude.ai/artifact/RdNyBrkHDJm1dhRJVzMybY

## Modelo de datos

| Clase | Qué es | Datos principales |
|---|---|---|
| `Obra` (abstracta) | La obra, sin importar cuántas copias haya | título, subtítulo, año, idioma (ISO), contribuciones, editorial, materias |
| `Libro` / `Revista` / `Audiovisual` | Tipos de obra | ISBN, páginas, edición / ISSN, número, fecha / EAN, formato, duración, edad mínima |
| `Seccion` | Zona de la biblioteca (dato de cada biblioteca, no del código) | código del tejuelo (fijo), nombre, planta, lugar, orden, activa |
| `Ejemplar` | Una copia física | código de barras, obra, sección, signatura (ubicación = sección + signatura), estado físico, solo sala, alta, valor de reposición, baja |
| `Socio` | Persona con carnet | nombre, apellidos, DNI/NIE, nacimiento (→ edad y tipo), contacto, alta, caducidad, estado, multas |
| `Contacto` / `Direccion` | Objetos de valor | email, teléfono / vía, número, CP, municipio, provincia |
| `Prestamo` | Un ejemplar prestado a un socio | fechas, renovado, cargo, estado al devolver |
| `AvisoReserva` | Copia apartada para el primero de la cola | ejemplar, socio, fecha, fecha límite, motivo |
| `Pago` | Recibo de una multa | socio, importe, fecha, concepto |
| `Biblioteca` | Aplica las reglas sobre el almacén que recibe | nombre, municipio, dirección y unidad de trabajo |

Tarifas por tipo de obra: Libro 21 días y 0,50 €/día (reposición por defecto 20 €), Revista 7 días y 0,75 €/día (6 €),
Audiovisual 3 días y 1,00 €/día (15 €). Tipos de socio por edad: Infantil (<14) 3 préstamos, Adulto 5, Mayor (65+) 5.

## Reglas de negocio

- **Prestar** una copia: el ejemplar debe ser prestable (no de baja, no solo sala, no dañado), no estar prestado ni
  apartado; el socio no puede estar de baja ni suspendido, ni tener el carnet caducado ni multas, ni superar el límite
  de sus condiciones (tipo + nivel), ni tener ya otra copia de la misma obra, y debe tener la edad mínima del audiovisual.
- **Multa** = tarifa diaria del tipo × días de retraso, con **tope en el valor de reposición del ejemplar**.
  Si vuelve **dañado** se cobra su valor de reposición y la copia queda fuera de préstamo.
- **Renovar**: suma otro plazo al límite. Una vez, o más si su nivel lo da (hasta 5). No si está vencido, si alguien
  espera la obra o si el socio tiene algún impedimento.
- **Lista de espera por obra**: solo si no hay copias libres. La primera copia que quede libre (devuelta o nueva)
  se aparta para el primero de la cola con un `AvisoReserva`; **nunca se presta sola**. Tiene 3 días para aceptarla
  (contando el día en que le toca; desde Mi biblioteca o en el mostrador) y, tras aceptar, 3 más para recogerla. El
  préstamo empieza cuando el mostrador se la entrega. Si renuncia o deja pasar un plazo, pasa al siguiente. Los dos
  plazos son datos de la biblioteca (`PATCH /avisos/plazos`).
- **Plan de fidelidad** (diseño: https://claude.ai/artifact/HuCuRdyeYstom3FCwhkZtJ): todos los socios participan
  desde el alta, gratis y sin trámites. Puntuación = **antigüedad** (25 por año completo, hasta 20 años; nunca se
  pierde) + **uso** de los últimos 12 meses (10 por devolver a tiempo y sin cargo, 5 por recoger una reserva; como
  mucho 100 por semana). Niveles de fábrica: Lector 0, Lector habitual 150 (+1 préstamo, +1 renovación, +2 días para
  recoger), Gran lector 400 (+2/+2/+4) y Lector de honor 700 (+3/+2/+4); un sello cada 5 años. Los puntos se apuntan
  solos en la misma operación (nadie los apunta a mano); la puntuación se calcula, no se guarda. Los beneficios solo
  suman y quedan en pausa con multas, suspensión o carnet caducado. Todo es configurable (`PATCH /fidelidad`).
- **Actividades** (clubs de lectura, talleres, cuentacuentos...; categorías libres de cada biblioteca): gratis y sin
  prioridad para nadie. Con aforo, quien llega sin sitio entra en la **lista de espera** y, si alguien se da de baja
  (hasta que empieza) o se amplía el aforo, la plaza pasa al primero que esperaba. La inscripción se cierra N horas
  antes (2 por defecto). El personal marca la **asistencia** (también de quien viene sin apuntarse, si queda sitio):
  suma los puntos de la actividad (20 por defecto); desmarcarla apunta una **anulación** en negativo. Solo quien
  vino **valora** (1 a 5 estrellas y un comentario que solo lee el personal), hasta 30 días después: 5 puntos. La
  media se publica a partir de 3 valoraciones. No venir con plaza cuenta como **inasistencia**, sin sanción.
- **Temporadas** (ruta de retos trimestral): cada temporada tiene una o varias **rutas** por tramo de edad (el socio
  sigue la primera que encaje con su edad el primer día) con 1 a 12 **retos** de un catálogo cerrado que el programa
  comprueba solo: tema nuevo (no llevado el año anterior), tipo de obra, sección, obra anterior a un año, asistencias,
  valoraciones y devoluciones a tiempo (a cero si alguna llega tarde). El **recorrido** da premios al cumplir cierto
  número de retos (de fábrica: 1 sello «Primer paso», 2 cartón, 3 +20 puntos, 4 marcapáginas, 5 +30) y completar la
  ruta da el **sello de temporada** (se queda para siempre), el certificado imprimible y 50 puntos. Los puntos de la
  ruta no cuentan para el tope semanal. Se revisa al prestar, devolver, marcar asistencia y valorar; cada casilla se
  apunta una sola vez y lo ganado no se quita. El avance se calcula; solo se guardan sellos y puntos. Empezada una
  temporada, solo cambian el nombre y el fin.
- **Pagos**: `biblioteca.pagar_multa(socio, importe, fecha, concepto)` cobra y guarda el recibo.

## Ejecutar

```bash
python -m venv .venv                              # solo la primera vez
.venv\Scripts\activate                            # Windows (Linux/macOS: source .venv/bin/activate)
python -m pip install -r requirements-dev.txt     # dependencias + pytest + httpx
python main.py                                    # demo de consola sobre una base SQLite temporal
python main.py demo.db                            # demo guardando la base en demo.db
python -m pytest -q                               # 678 pruebas (reglas en memoria; la API, sobre SQLite)
python -m pytest -q --almacen sqlite              # las mismas pruebas con las reglas sobre SQLite
# Sobre Postgres: cada prueba trabaja en un esquema propio que se borra al terminar.
# BIBLIOTECA_PRUEBAS_POSTGRES=postgresql+psycopg://USUARIO:CLAVE@localhost:5432/biblioteca_pruebas
python -m pytest -q --almacen postgres
ruff check .                                      # estilo y errores (reglas en pyproject.toml)
```

## Base de datos

Esquema visual (tablas, claves, índices y de qué clase sale cada dato):
https://claude.ai/artifact/THVfYHCBBPZWXchZ4DdkcR

```bash
# La URL se lee de DATABASE_URL; sin ella, sqlite:///biblioteca.db en la carpeta actual.
alembic upgrade head                              # crea o pone al día el esquema
alembic current                                   # versión aplicada
alembic revision --autogenerate -m "cambio"       # tras tocar tablas.py: propone la migración (revísala)
alembic upgrade head --sql                        # solo muestra el SQL, sin tocar nada
```

> **Antes de `alembic upgrade head`** en una base con datos, copia el fichero `.db`. La migración 0003
> parte cada ubicación antigua por el primer espacio («N CER qui» → sección N + signatura «CER qui»), crea
> cada sección con planta «Sin indicar» para que la completes en la pantalla Secciones y manda lo que no
> empiece por un código válido a la sección SIN. `alembic downgrade 0002` vuelve a juntar la ubicación.

> La migración **0004** (portal del socio) crea la tabla `codigos_acceso` y añade `version_sesion` a las
> cuentas: no toca datos existentes, pero haz la copia igualmente (`.db` o `pg_dump`). `alembic downgrade 0003`
> la deshace y borra los códigos de acceso pendientes.

> La migración **0005** (avisos) crea `notificaciones`, `plantillas_aviso`, `ajustes_avisos` y
> `suscripciones_push`, y añade `recordatorios` a los socios (todos empiezan con `true`). No cambia datos
> existentes; aun así, copia antes el `.db` (o `pg_dump`). `alembic downgrade 0004` la deshace y **borra el
> registro de avisos, los textos personalizados y los dispositivos suscritos**.

> La migración **0006** añade `prestamos.desde_lista` (préstamos que vienen de un turno de la lista de espera).
> `alembic downgrade 0005` la deshace.

> La migración **0007** cambia el turno de la lista de espera: añade `avisos.aceptado_el` y la tabla
> `ajustes_reservas` (plazos), quita `avisos.motivo` y cambia los tipos de aviso (fuera «Préstamo desde la lista
> de espera», con sus envíos registrados; entran el recordatorio del día 2 y el último aviso). Los avisos y
> préstamos que ya hubiera se conservan. **Copia antes la base** (`.db` o `pg_dump`). `alembic downgrade 0006`
> la deshace, pero se pierde qué avisos estaban aceptados y los plazos personalizados.

> La migración **0008** añade el plan de fidelidad: `ajustes_fidelidad`, `niveles_fidelidad` y `movimientos_puntos`
> (rellenada con el histórico: 10 puntos por cada devolución a tiempo y sin cargo y 5 por cada recogida de la lista
> de espera), y cambia `prestamos.renovado` (sí/no) por `prestamos.renovaciones` (0 a 5). **Copia antes la base**.
> `alembic downgrade 0007` la deshace y borra los apuntes de puntos y las reglas personalizadas.

> La migración **0009** añade `actividades`, `inscripciones`, `valoraciones`, `movimientos_puntos.inscripcion_id`
> (con el motivo nuevo ANULACION, el único negativo), `ajustes_fidelidad.puntos_valoracion` y cinco tipos de aviso.
> **Copia antes la base**. `alembic downgrade 0008` la deshace y borra actividades y sus puntos.

> La migración **0010** añade `temporadas`, `rutas_temporada`, `retos`, `premios_ruta`, `sellos_temporada` y
> `movimientos_puntos.temporada_id` + `casilla` (motivo nuevo RUTA). **Copia antes la base**. `alembic downgrade 0009`
> la deshace y borra temporadas, sellos y puntos de la ruta.

> La migración **0011** (protección de datos) añade a `socios` el tutor, `baja_el`, `anonimizado_el` y `tramo`,
> permite vacíos en `documento`, `fecha_nacimiento` y `email` solo si el socio está anonimizado, crea
> `ajustes_privacidad` y el aviso BAJA_INACTIVIDAD. Los socios ya de baja toman la fecha de la migración como día
> de baja. **Copia antes la base**. `alembic downgrade 0010` solo funciona si no hay ningún socio anonimizado
> (sus datos ya no existen): en ese caso, restaura la copia.

> La migración **0012** (personal) añade a `cuentas` el `nombre` del personal y `debe_cambiar_contrasena`, y el
> rol ADMINISTRADOR. Las cuentas de bibliotecario que ya había **pasan a administrador** (podían hacerlo todo) y
> toman como nombre lo que va antes de la @ de su email. `alembic downgrade 0011` las devuelve a bibliotecario.

> La migración **0013** (auditoría) crea la tabla `auditoria` y el plazo `ajustes_privacidad.meses_auditoria`
> (24 meses). `alembic downgrade 0012` borra el registro.

> **Cuidado**: `alembic downgrade base` borra todas las tablas y sus datos. Haz antes una copia
> del fichero `.db` (o `pg_dump` en Postgres) y prueba con `--sql` qué va a ejecutar.

En código: `Biblioteca(nombre, municipio, uow=UnidadDeTrabajoSql(crear_motor()))`.
- **Dinero en céntimos enteros** (`2050` = 20,50 €): exacto en SQLite y Postgres; el dominio sigue con `Decimal`.
- **La base de datos también vigila**: un préstamo abierto por copia (índice único parcial), un aviso por copia,
  un socio una vez por cola, un documento por socio, ISBN/EAN únicos, importes y estados válidos (CHECK).
- **Nada se borra**: bajas lógicas; las claves foráneas impiden borrar lo que tiene historia.
- **Transacción por operación** y **mapa de identidad** (una fila, un objeto); los cambios en objetos ya
  guardados se detectan y se escriben al confirmar.

> **Windows**: `zoneinfo` no encuentra `Europe/Madrid` sin el paquete `tzdata`
> (`ZoneInfoNotFoundError`). Va en `requirements.txt`.

## API (FastAPI)

Diseño aprobado (endpoints, esquemas, roles, errores): https://claude.ai/artifact/TjWEReujz8i8KcjTHVBaHs

```bash
# 1. Configuración: copia .env.example como .env y rellena BIBLIOTECA_JWT_SECRETO
python -c "import secrets; print(secrets.token_urlsafe(48))"
# 2. Esquema al día y primer administrador (pide la contraseña sin mostrarla; no hay ninguna por defecto).
#    El resto del personal se da de alta en la pantalla Personal.
alembic upgrade head
python -m biblioteca.api crear-personal --nombre "Marta Gil" --email marta@biblioteca.es
# Si el único administrador olvida su contraseña: una provisional desde la consola del servidor
python -m biblioteca.api restablecer-contrasena --email marta@biblioteca.es
python -m biblioteca.api sembrar-demo         # opcional: secciones, obras, socios, un retraso, multas, un aviso, actividades y la ruta del trimestre
# 3. Arrancar en local y abrir http://127.0.0.1:8000/ (interfaz) o /docs (API)
uvicorn biblioteca.api.app:create_app --factory --reload
```

- **Solo transporte**: cada endpoint traduce JSON <-> llamada a la `Biblioteca`. Reglas, dominio y base de datos no cambian.
- **Sesión**: `POST /api/v1/auth/token` (formulario `username`=email, `password`) devuelve un JWT de 30 min.
  Se envía como `Authorization: Bearer …`. Contraseñas solo como hash argon2.
- **Roles**: el **administrador** gestiona todo y además al personal (`/api/v1/personal`); el **bibliotecario**,
  todo menos el personal; el **socio** ve y gestiona solo lo suyo (ficha, préstamos, avisos,
  recibos, renovar, reservar, aceptar o renunciar a su copia apartada, su email y teléfono). Pedir lo de otro da
  403. Aceptar (`POST /avisos/{codigo}/aceptar`) no es un préstamo: el préstamo empieza cuando el personal se la
  entrega en el mostrador (`POST /prestamos`).
- **Personal sin contraseñas ajenas**: el administrador da de alta, edita (nombre, email, rol), da de baja,
  reactiva o pone una **contraseña provisional** (`XXXX-XXXX-XXXX`, se muestra una vez). Con ella solo se puede
  ver la sesión y cambiarla (`403 CAMBIAR_CONTRASENA` en todo lo demás); la web lo pide nada más entrar. Nadie se
  da de baja ni se cambia el rol a sí mismo, así siempre queda un administrador activo. Dar de baja cierra las
  sesiones; la cuenta se conserva.
- **Registro de auditoría**: cada POST, PUT, PATCH o DELETE de la API queda apuntado solo (middleware): cuenta,
  ruta de la operación, sus parámetros (`id_socio=5`), código HTTP (también los intentos rechazados, como una
  contraseña mal puesta) e IP. **Nunca el cuerpo**: ni contraseñas ni datos personales. Se consulta en
  `GET /api/v1/auditoria` y en la pantalla **Registro** (solo administradores) y se borra pasados los meses
  fijados en Privacidad (24 por defecto).
- **Cuentas de socio sin contraseñas puestas por el personal**: `POST /socios/{id}/codigo-acceso` (personal) da un
  código de un solo uso (`XXXX-XXXX`, 72 h, se guarda solo su hash y anula los anteriores). El socio lo usa en
  `POST /auth/activar` con su carnet y una contraseña nueva: crea la cuenta o, si olvidó la contraseña, la cambia.
  Cambiar la contraseña o activar con código **cierra todas las sesiones** de esa cuenta (el token lleva `ver`).
- **Portal del socio**: `GET /socios/{id}/condiciones` (límite, plazos, renovaciones y días para recoger según su
  `PoliticaSocio`), `GET /socios/{id}/reservas` (listas de espera con su puesto), `PATCH /socios/{id}/contacto`
  (solo email y teléfono) y `motivo_no_renovar` en sus préstamos abiertos.
- **Intentos de entrar**: `POST /auth/token` y `/auth/activar` admiten 5 fallos por cuenta (email o carnet) y 20 por
  IP cada 15 minutos (`BIBLIOTECA_INTENTOS_POR_CUENTA`, `BIBLIOTECA_INTENTOS_POR_IP`); después, 429 con
  `Retry-After`. Con Docker, el proxy HTTPS (perfil `https`) ya pasa la IP real del cliente; con otro proxy, ver el
  apartado Docker o todos los socios compartirán la IP del proxy.
- **Catálogo público** (`GET /obras`, `/obras/{id}`, `/obras/{id}/ejemplares`): sin cuenta, para el **quiosco de la
  entrada** o la web. Dice dónde está cada copia (`ubicacion`) y si está libre (`situacion`), nunca quién la tiene.
  Filtros combinables en `GET /obras`: texto en todo (`q`) o en un campo (`titulo`, `autor`, `materia`; uno solo a
  la vez), `tipo` (`libro`, `revista`, `audiovisual`), `disponibles=true` (alguna copia que se pueda llevar ya) y
  `orden=recientes` (lo último catalogado primero).
  `GET /secciones` da las secciones activas (nombre, planta, lugar); el personal gestiona con `?todas=true`,
  `POST /secciones`, `PATCH /secciones/{codigo}` y `POST /secciones/{codigo}/retirar|reactivar`. Las copias
  se dan de alta con `seccion` (código) y `signatura`.
  Límite de consultas por IP y minuto (`BIBLIOTECA_LIMITE_PUBLICO_POR_MINUTO`).
- **Actividades**: `GET /actividades` (próximas, o `?pasadas=true`), `/actividades/{id}` y
  `/actividades/{id}/calendario.ics` son públicos (quiosco, web; nunca dicen quién va). El personal programa
  (`POST`, `PATCH`, `/duplicar`, `/cancelar`), ve la lista (`/inscripciones`), marca `PUT /asistencia/{socio}`, lee
  `/valoraciones` y el balance `/resumen`. El socio (o el personal por él) se apunta
  (`POST /actividades/{id}/inscripciones`), se da de baja (`DELETE .../inscripciones/{socio}`), valora
  (`POST /actividades/{id}/valoraciones`) y ve las suyas en `GET /socios/{id}/actividades`. Las horas sin zona se
  entienden en hora de Madrid.
- **Temporadas**: `GET /temporadas/actual` es público (rutas con la frase de cada reto, premios). El personal usa
  `GET/POST /temporadas`, `GET/PATCH /temporadas/{id}` y el vocabulario `GET /temporadas/tipos-reto`. El socio ve su
  progreso, el sello de la temporada y todos sus sellos en `GET /socios/{id}/temporada`.
- **Errores** en formato Problem Details con `codigo` estable: 404 `NO_ENCONTRADO`, 409 `REGLA_INCUMPLIDA` /
  `DUPLICADO` / `CONFLICTO`, 422 `DATO_INVALIDO`, 401, 403, 429, 500 (el detalle técnico solo va al log).
- **Fechas**: el cliente nunca envía la fecha de una operación; "hoy" es el del servidor en Madrid.
- **Dinero** como texto (`"20.50"`) para que llegue exacto. **Listados** paginados (`limite` hasta 100, `desde`).

> **Seguridad en producción**: el secreto JWT solo en variables de entorno o gestor de secretos (si se filtra,
> cámbialo: invalida todas las sesiones). Sirve la API detrás de HTTPS. No uses `--reload` y no la ejecutes como
> root. El límite de peticiones es por proceso: con varios procesos o detrás de un proxy, ponlo también en el proxy
> y arranca uvicorn con `--proxy-headers --forwarded-allow-ips=<IP del proxy>` para ver la IP real del cliente.

## Protección de datos

Tutor obligatorio para los menores de 14 años, descarga de todos los datos del socio (portal y ficha),
anonimización a petición o al pasar el plazo tras la baja, historial de préstamos que deja de estar ligado
al socio pasado un tiempo y texto informativo editable. Los plazos se aplican solos una vez al día (proceso
de avisos). API: `GET /privacidad/informacion` (pública), `GET/PATCH /privacidad` y `POST /privacidad/aplicar`
(personal), `GET /socios/{id}/datos` (el socio o el personal), `POST /socios/{id}/anonimizar` (personal, con el
número de carnet como confirmación).

> **Importante**: el programa ayuda a cumplir el RGPD y la LOPDGDD, pero el responsable del tratamiento es la
> entidad titular de la biblioteca. Lee [docs/privacidad.md](docs/privacidad.md) antes de usarlo con socios reales:
> DPD, registro de actividades de tratamiento (con plantilla), texto informativo y plazos. Anonimizar es
> irreversible.

## Importar el catálogo

Dos maneras de no teclear fichas:

- **Rellenar desde ISBN** (pantalla Catalogar): busca el libro en la Biblioteca Nacional (SRU) y en Open Library,
  rellena el formulario y el personal lo revisa antes de pulsar «Catalogar». No guarda nada por sí solo.
  Fuentes y orden en `BIBLIOTECA_FUENTES_ISBN` (vacío = ninguna); `BIBLIOTECA_CONTACTO_FUENTES` pone el email
  o la web de la biblioteca en el User-Agent. API: `GET /api/v1/catalogo/isbn/{isbn}` (solo personal;
  404 si nadie lo tiene, 503 `FUENTE_NO_DISPONIBLE` si no responde ninguna).
- **Importar un fichero MARC 21** (MARCXML o ISO 2709 en UTF-8, también `.gz`) desde la consola. Por defecto
  **simula**: valida todo, cuenta lo que pasaría y no guarda nada.

```bash
# 1. Simular (no cambia la base). El perfil dice dónde vienen las copias; sin perfil, solo fichas.
python -m biblioteca.api importar BN_MON_07_22_MARCXML.xml --perfil docs/importacion/perfil-bne.json --prefijo bne: --rechazos rechazos.csv
# 2. Revisa el informe y rechazos.csv. Haz una COPIA DE SEGURIDAD de la base y entonces:
python -m biblioteca.api importar BN_MON_07_22_MARCXML.xml --perfil docs/importacion/perfil-bne.json --aplicar
# Con Docker (el contenedor no ve tus carpetas: monta la del fichero en solo lectura):
docker compose run --rm -v "$PWD/datos:/datos:ro" api python -m biblioteca.api importar /datos/catalogo.xml
```

> **Cuidado**: `--aplicar` da de alta obras y copias de verdad. No borra ni cambia nada de lo que ya hay, pero
> deshacer una importación grande es trabajo: copia antes la base (`cp biblioteca.db biblioteca.db.bak`, o el
> `pg_dump` de la sección Docker) y simula siempre primero.

- **Reglas**: solo libros (revistas y vídeo se rechazan con su motivo). Un registro sin ISBN, año, páginas o con
  un idioma que el catálogo no tiene **se rechaza** (no se inventan datos); el informe los cuenta por motivo.
  Los ISBN-10 se convierten a 13. Un ISBN que ya está no se repite: solo se añaden sus copias nuevas. Volver a
  importar el mismo fichero no duplica nada. Se guarda por lotes (`--lote 200`): si falla a mitad, lo anterior queda.
- **Perfil** (JSON, ver `docs/importacion/`): campo MARC de las copias (p. ej. `949`) y sus subcampos (código,
  signatura, ubicación, biblioteca), qué bibliotecas de origen interesan y a qué **sección nuestra** va cada
  ubicación de origen. Las secciones tienen que existir antes. Sin signatura válida se propone la habitual
  (`CER qui`).
- **Catálogos abiertos para probar**:
  - *Bibliografía Española. Monografías* (BNE, CC BY 4.0: cita la fuente y la fecha, no alteres el contenido):
    `https://www.bne.es/media/datosgob/bibliografia/monografias/BN_MON_07_22_MARCXML.xml` (también `.mrc`).
    Solo fichas: úsalo con `perfil-bne.json`.
  - *Bibliotecas Públicas de Madrid. Catálogo de libros* (datos.madrid.es, mensual, MARC XML con ejemplares):
    `catalogoAAAAMMDD.gz`. Revisa sus condiciones de uso y mira en el fichero en qué campo vienen las copias antes
    de adaptar `perfil-red-con-copias.json`.

## Docker

`compose.yaml` levanta cinco servicios: **db** (Postgres 18, sin puerto hacia fuera), **migrar** (aplica
`alembic upgrade head` y termina), **api** (la API con la interfaz web, en `http://127.0.0.1:8000/`) y
**avisos** (barrido cada 5 minutos y reparto cada minuto de los emails y notificaciones; misma imagen, sin
puertos) y **copias** (copia diaria de la base con rotación, ver abajo). Los de la aplicación arrancan solo cuando la base está sana y la migración ha terminado bien. Con
`--profile correo` se añade **mailpit**, un buzón falso para desarrollo en `http://127.0.0.1:8025/`.

```bash
cp .env.example .env            # Windows: copy .env.example .env
# Rellena en .env POSTGRES_PASSWORD, BIBLIOTECA_APP_CLAVE y BIBLIOTECA_JWT_SECRETO, cada una con:
python -c "import secrets; print(secrets.token_urlsafe(32))"
docker compose up -d --build
docker compose ps                                                     # api "healthy"
docker compose run --rm api python -m biblioteca.api crear-personal --nombre "Marta Gil" --email marta@biblioteca.es
docker compose run --rm api python -m biblioteca.api sembrar-demo     # opcional, solo en base vacía
docker compose logs -f api
```

- **Seguridad**: la API corre con el usuario `biblioteca` (uid 10001, nunca root), sistema de ficheros de solo
  lectura, sin capacidades de Linux y sin poder escalar privilegios. Se conecta con el rol `biblioteca_app`, que
  solo lee y escribe datos (no crea ni borra tablas); las migraciones usan el dueño (`POSTGRES_USER`).
- **Secretos** solo en `.env` (está en `.gitignore`). Compose se niega a arrancar si falta alguno.
- El rol `biblioteca_app` se crea **solo la primera vez** que se inicia el volumen
  (`docker/postgres/01-rol-app.sh`). Para cambiar su clave después, usa `ALTER ROLE` (ver el script).
- **Windows**: `.gitattributes` obliga a que los `.sh`, el `Dockerfile` y los `.yaml` lleguen con finales LF.
  Si ves `password authentication failed for user "biblioteca_app"`, el script de inicio no se ejecutó
  (p. ej. tenía CRLF): vuelve a sacar el fichero de Git y crea de nuevo el volumen (ver aviso de `down -v`).
- **Un solo proceso** de uvicorn: el límite de consultas del catálogo público vive en memoria. A la red se sirve
  por HTTPS con el perfil `https` (ver abajo).
- Imagen publicada por el CI en cada push a `main`: `ghcr.io/angelkaifer/biblioteca-municipal:main`
  (úsala con `BIBLIOTECA_IMAGEN=... docker compose up -d --no-build`).

**Avisos por email y en el móvil**

1. En `.env`: `BIBLIOTECA_CORREO=smtp`, el servidor (`BIBLIOTECA_SMTP_*`), el remitente y
   `BIBLIOTECA_URL_PUBLICA` (ver `.env.example`). Para probar sin enviar nada de verdad, usa Mailpit
   (instrucciones al principio de `compose.yaml`) y `docker compose --profile correo up -d`.
2. Para el móvil: `docker compose run --rm api python -m biblioteca.avisos claves-push` y copia las tres líneas
   en `.env`. La privada es secreta y solo la recibe el contenedor `avisos`. El push necesita la web en **https**.
3. `docker compose run --rm avisos python -m biblioteca.avisos prueba --para tu@email.es` comprueba el correo.
4. En la pantalla **Mensajes** pulsa «Activar avisos». Solo se avisa de lo ocurrido desde ese día.

- El dominio del remitente necesita **SPF y DKIM** (lo da el proveedor de correo) o los avisos acabarán en spam.
- La contraseña SMTP la reciben `api` (envía al momento el código de acceso y el correo de prueba) y `avisos`.
- Dos contenedores `avisos` a la vez no duplican nada: un cerrojo de Postgres deja trabajar solo a uno y la
  clave única de cada aviso impide enviarlo dos veces.

**HTTPS en la red de la biblioteca** (perfil `https`)

La API solo escucha en `127.0.0.1`. Para que entren los puestos del mostrador, el quiosco y los móviles de los
socios, el servicio **caddy** (Caddy 2) sirve la web por HTTPS en los puertos 80 y 443 del equipo, redirige
`http://` a `https://`, añade HSTS y pasa a la API la IP real de cada cliente (la API solo se fía de la IP fija del
proxy, así nadie se salta el límite de peticiones inventándose otra).

```bash
# En .env:
#   BIBLIOTECA_DOMINIO=biblioteca.lan, 192.168.1.10     # nombre(s) o IP del servidor en la red
#   BIBLIOTECA_TLS=internal                             # o tu email con un dominio público (Let's Encrypt)
#   BIBLIOTECA_URL_PUBLICA=https://biblioteca.lan
docker compose --profile https up -d
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt biblioteca-raiz.crt   # solo con «internal»
```

- **Red local sin dominio público (`internal`)**: Caddy crea su propia autoridad de certificados. Instala
  `biblioteca-raiz.crt` una vez en cada equipo y móvil que vaya a entrar (Windows: doble clic → Instalar →
  «Entidades de certificación raíz de confianza»; Android: Ajustes → Seguridad → Instalar certificado; iPhone:
  abrir el fichero, instalar el perfil y activarlo en Ajustes → General → Información → Confianza de
  certificados). Sin eso el navegador avisa de que la conexión no es segura y el **push en el móvil no funciona**.
  Para que `biblioteca.lan` funcione, dalo de alta en el router (DNS local) o usa la IP.
- **Dominio público (Let's Encrypt)**: pon tu email en `BIBLIOTECA_TLS`; el dominio debe apuntar a este equipo y
  el puerto 80 llegar desde internet. No hay que instalar nada en los móviles.
- **Cortafuegos**: los puertos 80 y 443 se abren en todas las interfaces del equipo. Permite solo la red de la
  biblioteca (Windows: regla de entrada para 443 con ámbito «Subred local»). No abras 443 en el router salvo que
  quieras que el portal del socio se vea desde fuera.
- El volumen `caddy-datos` guarda los certificados y la **clave privada de la autoridad propia**: no lo borres
  (habría que volver a instalar la raíz en todos los equipos) ni lo compartas.
- La red interna entre Caddy y la API es `172.31.254.0/27` (Caddy en `.2`; la API toma una de `.16/28`); si
  choca con otra red del equipo, cambia `BIBLIOTECA_RED_FRONTAL`, `BIBLIOTECA_RED_FRONTAL_DINAMICA` y
  `BIBLIOTECA_IP_PROXY` en `.env`.

**Copias de seguridad**

El servicio **copias** hace una copia diaria de la base (`pg_dump`, formato propio de Postgres) a partir de
`BIBLIOTECA_COPIA_HORA` (03:00 por defecto, hora de la biblioteca). Si el equipo estaba apagado a esa hora, la
copia del día se hace en cuanto arranca. Cada copia se comprueba (`pg_restore --list`) y lleva su suma SHA-256.

- **Rotación**: se guarda la más reciente de cada uno de los últimos 7 días, 4 semanas y 6 meses que tengan copia
  (`BIBLIOTECA_COPIAS_DIARIAS/SEMANALES/MENSUALES`); el resto se borra. Con los valores por defecto hay unas
  14 copias y la más antigua tiene unos 6 meses.
- **Dónde**: en el volumen `copias` de Docker. Para verlas y llevarlas a otro disco, pon una carpeta del equipo en
  `BIBLIOTECA_CARPETA_COPIAS` (p. ej. `./copias` o `D:/copias-biblioteca`). **Una copia en el mismo disco no
  protege de que el disco se rompa**: llévala con regularidad a un disco externo o a un NAS.
- Las copias **contienen datos personales** (RGPD): la carpeta solo la puede leer el usuario `postgres` del
  contenedor (`chmod 700`). Guarda las copias externas cifradas o bajo llave. Un socio anonimizado sigue en las
  copias antiguas hasta que la rotación las borra (6 meses por defecto); ver `docs/privacidad.md`.
- En Linux, si usas una carpeta del equipo, el servicio la pone a nombre del uid 999 (`postgres`) y modo 700.

```bash
docker compose run --rm copias copiar          # copia ahora (antes de actualizar, por ejemplo)
docker compose run --rm copias listar
docker compose run --rm copias restaurar       # SIMULACIÓN con la última: la restaura en una base temporal,
                                               # comprueba que trae datos y la borra. No toca nada.
```

> **Cuidado: restaurar sustituye los datos actuales** por los de la copia; lo hecho después de la copia se pierde
> de la base en uso. Haz antes la simulación y una copia nueva (`copiar`). La base anterior **no se borra**: se
> guarda renombrada (`biblioteca_anterior_FECHA`) por si hay que volver atrás.

```bash
docker compose run --rm copias copiar                                   # copia del estado actual, por si acaso
docker compose stop api avisos
docker compose run --rm copias restaurar biblioteca-AAAAMMDD-HHMMSS.dump --aplicar
docker compose start api avisos
# Cuando compruebes que todo va bien, borra la anterior (te dice el nombre exacto):
docker compose exec db psql -U biblioteca_admin -d postgres -c 'DROP DATABASE "biblioteca_anterior_..."'
```

El CI hace en cada cambio una copia, la restaura de verdad sobre una base modificada y comprueba que la API
vuelve a funcionar con los datos de la copia.

> **Cuidado**: `docker compose down -v` **borra los volúmenes**: la base **y las copias** si están en el volumen
> `copias`. Para parar sin perder nada: `docker compose down` (sin `-v`).

## Contribuir

- `main` está protegida: los cambios entran por pull request con el CI en verde.
- El CI (`.github/workflows/ci.yml`) pasa en cada PR: `ruff`, pruebas en memoria, SQLite y Postgres
  (con las migraciones de ida y vuelta), pruebas de navegador y la imagen con una prueba de humo de Compose
  (salud, interfaz, datos de ejemplo y rol sin privilegios). Solo `main` publica la imagen.
- Dependabot propone cada semana actualizaciones de Python, Actions e imágenes de Docker.
- Nunca subas `.env`, bases `.db` ni copias: `.gitignore` ya los excluye.

## Interfaz web

Diseño aprobado: https://claude.ai/artifact/ArtC9hVjXphUZeNrvWvkQ7

Con la API arrancada, http://127.0.0.1:8000/ abre la vista del personal, `/mi/` el portal del socio y
`/quiosco/` el catálogo público.
No hay que instalar Node ni compilar: son ficheros fijos de `web/` que sirve la propia FastAPI y que solo hablan
con la API (como lo haría una app de móvil).

- **Personal** (`/app/`, cuenta de bibliotecario o administrador): **Mostrador** guiado por el código escaneado (prestar con carnet
  o DNI, devolver, devolver dañado, renovar, cobrar, entregar o renunciar a una copia apartada, marcar reparada;
  `F2` vuelve al código y `Esc` limpia), **Catálogo** (buscar, catalogar por tipo, copias con sección y signatura
  propuesta, lista de espera, bajas),
  **Secciones** (código del tejuelo, nombre, planta, lugar y orden; una mudanza se edita una vez y la ven todas
  sus copias; solo se retira una sección vacía), **Personal** y **Registro** (solo administradores: altas,
  bajas, roles, contraseñas provisionales y quién cambió qué), **Socios** (alta, ficha con nivel, préstamos, avisos y recibos, **código de acceso** al portal, suspender, baja), **Avisos**, **Actividades** (programar, duplicar, cancelar con aviso, lista para imprimir,
  apuntar o dar de baja, asistencia «Vino / No vino» y quien viene sin apuntarse, valoraciones y balance por
  categoría), **Fidelidad** (puntos, topes y niveles), **Temporadas** (rutas con sus retos y el recorrido de premios) e
  **Informes** del día. Las bajas piden escribir el código o el carnet para confirmar.
- **Mostrador sin conexión**: si el servidor (o la red, o la base de datos) no responde, el mostrador pasa solo a
  «Sin conexión con el servidor» y sigue prestando (código + carnet o DNI) y devolviendo. Lo apuntado se guarda en
  el navegador de ese puesto (`localStorage`: código, carnet escrito y quién lo apuntó) y el menú muestra
  «Sin conexión · N por enviar». Comprueba la conexión cada 15 s y, al volver, lo envía en orden y **con su día
  real** (`fecha` en `POST /prestamos` y `/devolver`, hasta 7 días atrás): el plazo y la multa se cuentan desde
  ese día. Lo que el servidor rechace (multas, copia ya prestada, socio desconocido…) queda como **conflicto**
  para resolverlo a mano y quitarlo de la cola. Una copia nunca puede salir antes del día de su última
  devolución. Con HTTPS (perfil `https`) o en `localhost` el navegador guarda además la aplicación: la vista del
  personal se abre aunque se recargue sin servidor, si esa pestaña ya tenía la sesión iniciada. Sin HTTPS
  funciona mientras la pestaña siga abierta.
- **Portal del socio** (`/mi/`, cuenta de socio; diseño: https://claude.ai/artifact/LXXDVUCZQ27zNZLhEbFzFb): pensado
  para el móvil, con pestañas abajo. El socio **activa su cuenta con el código** que le dan en el mostrador (o
  recupera así la contraseña). **Inicio** con lo urgente primero (copias apartadas, préstamos con «Renovar» o el
  motivo por el que no se puede, multa pendiente, **Tu nivel**, la **ruta de la temporada** y sus condiciones; «Tu ruta» muestra los retos, el recorrido, los sellos de temporada y el certificado para imprimir; «Tus puntos y cómo funciona» lleva al desglose, sellos, apuntes y
  niveles), **Préstamos** e **Historial** (de 20 en 20),
  **Reservas** (copias para recoger con «Ya no la quiero» y listas de espera con su puesto), **Buscar** (ficha con
  dónde está y «Avísame cuando esté libre»), **Actividades** (las suyas, con «Darme de baja», «Añadir a mi calendario» y «Valorar»;
  y la programación con «Apuntarme» o «Apuntarme a la lista de espera»), **Multas y recibos** y **Mi cuenta** (email y teléfono, contraseña,
  salir). El personal que entra en `/mi/` va a `/app/`, y un socio en `/app/` recibe un enlace a su portal.
- **Quiosco** (`/quiosco/`, sin cuenta): una sola caja busca a la vez en título, autor y tema, con filtros Todo /
  Libros / Revistas / Películas y «Solo disponibles» (también sin texto). El inicio muestra temas, **próximas actividades** y **novedades**;
  la ficha da la sección con su planta y lugar y el **tejuelo en grande**, y «Más de este autor» / «Más sobre este tema». Nunca dice quién tiene una
  copia. Botón **«A+ Letra más grande»** (letra un 25 % mayor; pasa a «Letra normal»). A los 50 s sin tocarlo pregunta «¿Sigues ahí?» y a los 60 s
  vuelve al inicio y quita la letra grande. En el PC de
  la entrada, ábrelo en modo kiosco del navegador, p. ej. `chrome --kiosk http://servidor:8000/quiosco/`.
  **Sin conexión con el servidor** sigue buscando en su **copia local del catálogo** (`GET /api/v1/catalogo`, sin
  disponibilidad ni datos de personas, guardada en IndexedDB y renovada cada 30 min con ETag/304; el servidor la
  calcula como mucho cada 5 min). Avisa de que no sabe qué está prestado y dice dónde suele estar cada obra. Con
  HTTPS o en `localhost` guarda también la aplicación, así que arranca aunque el navegador se reinicie sin red.
- **Seguridad**: el token vive en `sessionStorage` (se borra al cerrar la pestaña) y al caducar se vuelve a pedir la
  contraseña sin perder la pantalla. Los datos se pintan siempre como texto, nunca como HTML, y la cabecera
  `Content-Security-Policy` solo permite scripts del propio servidor.
- **Prueba de humo en navegador** (opcional):

```bash
python -m pip install playwright
python -m playwright install chromium            # o usa tu Chrome: set BIBLIOTECA_CHROME=C:\ruta\chrome.exe
python -m pytest -q tests/navegador
set BIBLIOTECA_CAPTURAS=capturas && python -m pytest -q tests/navegador   # además guarda capturas PNG
```

## Validaciones comunes

`biblioteca/dominio/validaciones.py` reúne las comprobaciones que antes se repetían en cada clase.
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
  (`Protocol`). Cada operación va en `with self._uow:`: se confirma entera o se deshace entera. Cambiar a base de
  datos es añadir otra implementación en `infraestructura/` y cambiar una línea en `main.py`.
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
- **Avisos con bandeja de salida** (diseño: https://claude.ai/artifact/5dLEdBYeK6zcNwViSPXdwc): la `Biblioteca` no
  envía nada; un barrido lee el estado y apunta cada aviso con una clave única por aviso y canal (no se repite
  aunque se barra dos veces) y el repartidor lo entrega, comprobando antes que siga teniendo sentido (si ya lo
  devolvió, se descarta) y reintentando a 1, 5, 30 y 120 minutos. El código de acceso sale al momento y el
  registro no lo guarda. Canales tras el puerto `CanalAviso`: email (SMTP) y Web Push; otro canal (p. ej. la API
  oficial de WhatsApp) es un adaptador más.
- **Para más adelante**: plazos, tarifas y límites en una `PoliticaPrestamo` configurable.

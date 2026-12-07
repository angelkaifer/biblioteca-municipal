"""Base de datos: migraciones de Alembic, persistencia real y reglas que vigila el esquema."""

from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import insert, inspect, select, text
from sqlalchemy.exc import IntegrityError

import fabricas as f
from biblioteca import Biblioteca, EstadoFisico, Prestamo
from biblioteca.aplicacion.actividades import ServicioActividades
from biblioteca.aplicacion.puertos import CampoBusqueda, FiltroObras
from biblioteca.dominio.actividades import EstadoInscripcion
from biblioteca.dominio.fidelidad import Beneficios, MotivoPuntos, MovimientoPuntos, NivelFidelidad
from biblioteca.dominio.temporadas import Reto, Ruta, Sello, Temporada, TipoReto
from biblioteca.infraestructura.sql import UnidadDeTrabajoSql, crear_motor
from biblioteca.infraestructura.sql import tablas as t
from biblioteca.infraestructura.sql import traductores as tr
from biblioteca.infraestructura.sql.migraciones import configuracion_alembic

MADRID = ZoneInfo("Europe/Madrid")


@pytest.fixture
def url(tmp_path):
    """Base vacía (SQLite o Postgres, según --almacen) con el esquema creado por la migración."""
    url = f.url_vacia(tmp_path)
    command.upgrade(configuracion_alembic(url), "head")
    return url


# ===================== Migraciones =====================
def test_la_migracion_crea_exactamente_el_esquema_de_tablas_py(url):
    motor = crear_motor(url)
    with motor.connect() as conexion:
        diferencias = compare_metadata(MigrationContext.configure(conexion), t.metadata)
    motor.dispose()
    assert diferencias == []


def test_la_migracion_se_puede_deshacer(url):
    command.downgrade(configuracion_alembic(url), "base")
    motor = crear_motor(url)
    assert set(inspect(motor).get_table_names()) == {"alembic_version"}
    motor.dispose()


COLUMNAS_0011 = (
    "tutor_nombre",
    "tutor_documento",
    "tutor_relacion",
    "tutor_email",
    "tutor_telefono",
    "baja_el",
    "anonimizado_el",
    "tramo",
)


def _registrar_socio_antes_de_0011(url, socio):
    """Guarda un socio en una base de datos con el esquema 0005-0010 y le asigna el id 1."""
    socio.asignar_id(1)
    fila = tr.fila_socio(socio)
    for columna in COLUMNAS_0011:
        del fila[columna]
    motor = crear_motor(url)
    with motor.begin() as c:
        c.execute(insert(t.socios).values(**fila))
    motor.dispose()
    return socio


def _fila_socio_antigua(socio):
    """Fila del socio tal como era antes de la migración 0005 (sin recordatorios ni lo de la 0011)."""
    fila = tr.fila_socio(socio)
    for columna in ("recordatorios", *COLUMNAS_0011):
        del fila[columna]
    return fila


def test_la_migracion_0003_reparte_las_ubicaciones_que_ya_habia_y_se_puede_deshacer(tmp_path):
    url = f.url_vacia(tmp_path)
    command.upgrade(configuracion_alembic(url), "0002")
    # Datos como los guardaba la versión anterior: ubicación en texto libre. Las demás tablas no
    # cambian en 0003, así que sus filas se escriben con los traductores de hoy (sin las
    # columnas que llegaron después).
    quijote, ana = f.libro(isbn=f.ISBN_QUIJOTE), f.socio("Ana")
    quijote.asignar_id(1)
    ana.asignar_id(1)
    copias = {"QJ-1": "N CER qui", "QJ-2": "n CER qui", "QJ-3": "Depósito", "QJ-4": "DVD SCO ali"}
    motor = crear_motor(url)
    with motor.begin() as c:
        filas = tr.filas_obra(quijote)
        c.execute(insert(t.obras).values(**filas["obras"]))
        c.execute(insert(t.metadata.tables[filas["detalle"][0]]).values(**filas["detalle"][1]))
        c.execute(insert(t.socios).values(**_fila_socio_antigua(ana)))
        for codigo, ubicacion in copias.items():
            c.execute(
                text(
                    "INSERT INTO ejemplares (codigo_barras, obra_id, ubicacion, estado_fisico, solo_sala, "
                    "fecha_alta, valor_reposicion_cent, de_baja) VALUES (:codigo, 1, :ubicacion, 'BUENO', "
                    "false, '2026-01-01', 2000, false)"
                ),
                {"codigo": codigo, "ubicacion": ubicacion},
            )
        # Préstamo abierto como se guardaba entonces (renovado sí/no; sin desde_lista, que es de la 0006).
        c.execute(
            text(
                "INSERT INTO prestamos (codigo_barras, socio_id, fecha_salida, plazo_dias, fecha_limite, "
                "renovado) VALUES ('QJ-1', 1, '2026-01-01', 21, '2026-01-22', false)"
            )
        )
    motor.dispose()

    command.upgrade(configuracion_alembic(url), "head")  # La copia prestada no impide recrear la tabla.
    bib = _abrir(url)
    assert [(s.codigo, s.nombre, s.planta) for s in bib.secciones()] == [
        ("DVD", "DVD", "Sin indicar"),
        ("N", "N", "Sin indicar"),
        ("SIN", "Sin sección (revisar)", "Sin indicar"),
    ]
    # "n CER qui" es N en minúscula; "Depósito" no es un código: va entero a SIN para revisarlo.
    assert {c.codigo_barras: c.ubicacion for c in bib.ejemplares} == {
        "QJ-1": "N CER qui",
        "QJ-2": "N CER qui",
        "QJ-3": "SIN Depósito",
        "QJ-4": "DVD SCO ali",
    }
    assert bib.prestamo_activo(bib.obtener_ejemplar("QJ-1")).socio.nombre == "Ana"
    bib._uow.cerrar()

    command.downgrade(configuracion_alembic(url), "0002")
    motor = crear_motor(url)
    with motor.connect() as c:
        filas = dict(c.exec_driver_sql("SELECT codigo_barras, ubicacion FROM ejemplares").fetchall())
        tablas = set(inspect(motor).get_table_names())
    motor.dispose()
    assert filas["QJ-1"] == "N CER qui" and filas["QJ-3"] == "SIN Depósito"
    assert "secciones" not in tablas


def test_la_migracion_0007_conserva_los_avisos_y_borra_los_de_prestamo_automatico(tmp_path):
    url = f.url_vacia(tmp_path)
    command.upgrade(configuracion_alembic(url), "0006")
    bib = _abrir(url)  # Datos de hoy que no tocan las tablas que cambian.
    f.preparar_secciones(bib)
    quijote = f.libro(isbn=f.ISBN_QUIJOTE)
    bib.agregar_obra(quijote)
    bib.agregar_ejemplar(f.ejemplar(quijote, "QJ-1"))
    bib._uow.cerrar()
    _registrar_socio_antes_de_0011(url, f.socio("Ana"))
    motor = crear_motor(url)
    with motor.begin() as c:  # Un aviso con motivo y un aviso al socio del tipo que desaparece.
        c.exec_driver_sql(
            "INSERT INTO avisos (codigo_barras, socio_id, fecha, fecha_limite, motivo) "
            "VALUES ('QJ-1', 1, '2026-01-05', '2026-01-08', 'Tiene multas')"
        )
        c.exec_driver_sql(
            "INSERT INTO notificaciones (socio_id, tipo, canal, clave, datos, destino, estado, intentos, "
            "creada) VALUES (1, 'PRESTADA_DE_LISTA', 'EMAIL', 'prestada:1:email', '{}', 'a@b.es', "
            "'DESCARTADA', 1, '2026-01-05 10:00:00+00')"
        )
    motor.dispose()

    command.upgrade(configuracion_alembic(url), "head")
    bib = _abrir(url)
    (aviso,) = bib.avisos
    assert (aviso.fecha, aviso.fecha_limite, aviso.aceptado) == (date(2026, 1, 5), date(2026, 1, 8), False)
    assert (bib.plazos_reserva.dias_para_aceptar, bib.plazos_reserva.dias_para_recoger) == (3, 3)
    bib.aceptar_reserva(aviso.socio, aviso.ejemplar, date(2026, 1, 6))
    bib._uow.cerrar()
    motor = crear_motor(url)
    with motor.connect() as c:
        assert c.exec_driver_sql("SELECT count(*) FROM notificaciones").scalar() == 0
    motor.dispose()

    command.downgrade(configuracion_alembic(url), "0006")
    motor = crear_motor(url)
    with motor.connect() as c:
        fila = c.exec_driver_sql("SELECT codigo_barras, motivo FROM avisos").one()
        tablas = set(inspect(motor).get_table_names())
    motor.dispose()
    assert fila == ("QJ-1", "Copia apartada por su turno en la lista de espera")
    assert "ajustes_reservas" not in tablas


def test_la_migracion_0008_cuenta_el_historico_y_las_renovaciones(tmp_path):
    url = f.url_vacia(tmp_path)
    command.upgrade(configuracion_alembic(url), "0007")
    bib = _abrir(url)  # Datos de hoy que no tocan las tablas que cambian.
    f.preparar_secciones(bib)
    quijote = f.libro(isbn=f.ISBN_QUIJOTE)
    bib.agregar_obra(quijote)
    bib.agregar_ejemplares(f.ejemplar(quijote, "QJ-1"), f.ejemplar(quijote, "QJ-2"))
    bib._uow.cerrar()
    ana = _registrar_socio_antes_de_0011(
        url, f.socio("Ana", fecha_alta=date(2020, 2, 1), caducidad_carnet=date(2030, 1, 1))
    )
    motor = crear_motor(url)
    columnas = (
        "codigo_barras, socio_id, fecha_salida, plazo_dias, fecha_limite, renovado, desde_lista, "
        "fecha_devolucion, multa_cent, estado_al_devolver"
    )
    with motor.begin() as c:
        # A tiempo, renovado y sin cargo; tarde con multa; y una recogida de la lista de espera, abierta.
        c.exec_driver_sql(
            f"INSERT INTO prestamos ({columnas}) VALUES "
            "('QJ-1', 1, '2026-09-01', 21, '2026-10-13', true, false, '2026-10-13', 0, 'BUENO'), "
            "('QJ-1', 1, '2026-10-14', 21, '2026-11-04', false, false, '2026-11-07', 150, 'BUENO'), "
            "('QJ-2', 1, '2026-11-20', 21, '2026-12-11', false, true, NULL, NULL, NULL)"
        )
    motor.dispose()

    command.upgrade(configuracion_alembic(url), "head")
    bib = _abrir(url)
    ana = bib.socios[0]
    assert [(m.fecha, m.motivo.name, m.puntos) for m in bib.movimientos_de(ana)] == [
        (date(2026, 10, 13), "DEVOLUCION", 10),
        (date(2026, 11, 20), "RESERVA", 5),
    ]
    assert [p.renovaciones for p in bib.historico] == [1, 0, 0]
    # 6 años x 25 = 150 + 15 de uso = 165: Lector habitual (+1 préstamo).
    puntuacion = bib.puntuacion(ana, date(2026, 12, 6))
    assert (puntuacion.total, puntuacion.nivel.nombre) == (165, "Lector habitual")
    assert bib.condiciones(ana, date(2026, 12, 6)).limite_prestamos == 6
    bib._uow.cerrar()

    command.downgrade(configuracion_alembic(url), "0007")
    motor = crear_motor(url)
    with motor.connect() as c:
        renovados = [bool(r) for r in c.exec_driver_sql("SELECT renovado FROM prestamos ORDER BY id").scalars()]
        tablas = set(inspect(motor).get_table_names())
    motor.dispose()
    assert renovados == [True, False, False]
    assert not {"movimientos_puntos", "niveles_fidelidad", "ajustes_fidelidad"} & tablas


def test_el_plan_de_fidelidad_sobrevive_al_cerrar_y_abrir(url):
    bib = _abrir(url)
    f.preparar_secciones(bib)
    quijote = f.libro(isbn=f.ISBN_QUIJOTE)
    bib.agregar_obra(quijote)
    qj1 = f.ejemplar(quijote, "QJ-1")
    bib.agregar_ejemplar(qj1)
    ana = f.socio("Ana", fecha_alta=date(2006, 1, 2), caducidad_carnet=date(2030, 1, 1))  # Gran lector.
    bib.registrar_socio(ana)
    bib.prestar(ana, qj1, date(2026, 1, 10))
    bib.renovar(qj1, date(2026, 1, 11))
    bib.renovar(qj1, date(2026, 1, 12))
    bib.devolver(qj1, date(2026, 1, 20))
    bib.cambiar_fidelidad(
        puntos_devolucion=20, niveles=[NivelFidelidad("Socio", 0), NivelFidelidad("Veterano", 300, Beneficios(1, 1, 1))]
    )
    bib._uow.cerrar()

    otra = _abrir(url)
    ajustes = otra.ajustes_fidelidad
    assert ajustes.puntos_devolucion == 20 and [n.nombre for n in ajustes.niveles] == ["Socio", "Veterano"]
    assert ajustes.niveles[1].beneficios == Beneficios(1, 1, 1)
    (apunte,) = otra.movimientos_de(otra.socios[0])
    assert (apunte.puntos, apunte.detalle) == (10, "Devolución a tiempo: «Don Quijote de la Mancha»")
    assert apunte.prestamo is otra.historico[0] and apunte.prestamo.renovaciones == 2
    otra.cambiar_fidelidad(niveles=[NivelFidelidad("Único", 0)])  # Se reescriben enteros.
    otra._uow.cerrar()
    assert [n.nombre for n in _abrir(url).ajustes_fidelidad.niveles] == ["Único"]


def _con_actividad(url: str):
    """Club del viernes 11/12/2026 con Ana (vino y valoró) y Luis (en espera); Ana además devolvió un libro."""
    bib = _abrir(url)
    f.preparar_secciones(bib)
    quijote = f.libro(isbn=f.ISBN_QUIJOTE)
    bib.agregar_obra(quijote)
    qj1 = f.ejemplar(quijote, "QJ-1")
    bib.agregar_ejemplar(qj1)
    ana, luis = f.socio("Ana"), f.socio("Luis")
    bib.registrar_socio(ana)
    bib.registrar_socio(luis)
    bib.prestar(ana, qj1, date(2026, 12, 1))
    bib.devolver(qj1, date(2026, 12, 2))
    act = ServicioActividades(bib._uow)
    club = act.crear(
        "Club de lectura",
        "Club",
        datetime(2026, 12, 11, 18, tzinfo=MADRID),
        datetime(2026, 12, 11, 19, tzinfo=MADRID),
        "Sala",
        aforo=1,
        descripcion="Nada",
    )
    act.inscribir(club, ana, datetime(2026, 12, 6, 10, tzinfo=MADRID))
    act.inscribir(club, luis, datetime(2026, 12, 6, 11, tzinfo=MADRID))
    act.marcar_asistencia(club, ana, True, datetime(2026, 12, 11, 18, tzinfo=MADRID))
    act.valorar(club, ana, 4, "Bien", datetime(2026, 12, 12, 10, tzinfo=MADRID))
    act.cancelar(
        act.crear(
            "Taller",
            "Taller",
            datetime(2026, 12, 20, 17, tzinfo=MADRID),
            datetime(2026, 12, 20, 18, tzinfo=MADRID),
            "Sala",
        ),
        "Sin ponente",
        datetime(2026, 12, 7, 9, tzinfo=MADRID),
    )
    bib._uow.cerrar()


def test_las_actividades_sobreviven_al_cerrar_y_abrir(url):
    _con_actividad(url)
    bib = _abrir(url)
    act = ServicioActividades(bib._uow)
    club, taller = act.proximas(datetime(2026, 12, 6, 9, tzinfo=MADRID)).elementos
    assert (club.titulo, club.aforo, club.descripcion, club.inicio) == (
        "Club de lectura",
        1,
        "Nada",
        datetime(2026, 12, 11, 17, tzinfo=timezone.utc),
    )
    assert taller.cancelada and taller.motivo_cancelacion == "Sin ponente"
    ana, luis = act.inscripciones(club)
    assert (ana.asistio, ana.con_plaza, luis.estado) == (True, True, EstadoInscripcion.EN_ESPERA)
    (valoracion,) = act.valoraciones(club)
    assert valoracion.inscripcion is ana and (valoracion.estrellas, valoracion.comentario) == (4, "Bien")
    apuntes = bib.movimientos_de(ana.socio)
    assert [(m.motivo, m.puntos) for m in apuntes] == [
        (MotivoPuntos.DEVOLUCION, 10),
        (MotivoPuntos.ASISTENCIA, 20),
        (MotivoPuntos.VALORACION, 5),
    ]
    assert apuntes[1].inscripcion is ana and apuntes[0].prestamo is bib.historico[0]
    act.marcar_asistencia(club, ana.socio, False, datetime(2026, 12, 12, 9, tzinfo=MADRID))
    assert [m.puntos for m in bib.movimientos_de(ana.socio)] == [
        10,
        20,
        -20,
        5,
    ]  # Por fecha: la anulación va al día 11.
    bib._uow.cerrar()


def test_la_migracion_0009_se_deshace_conservando_los_puntos_de_prestamos(url):
    _con_actividad(url)
    command.downgrade(configuracion_alembic(url), "0008")
    motor = crear_motor(url)
    with motor.connect() as conexion:
        assert conexion.execute(text("SELECT motivo, puntos FROM movimientos_puntos")).all() == [("DEVOLUCION", 10)]
        assert "actividades" not in inspect(conexion).get_table_names()
    motor.dispose()
    command.upgrade(configuracion_alembic(url), "head")


# ===================== Persistencia =====================
def _abrir(url: str) -> Biblioteca:
    return Biblioteca("Biblioteca del barrio", "Madrid", uow=UnidadDeTrabajoSql(crear_motor(url)))


def test_los_datos_sobreviven_al_cerrar_y_abrir(url):
    bib = _abrir(url)
    f.preparar_secciones(bib)
    quijote = f.libro(isbn=f.ISBN_QUIJOTE)
    bib.agregar_obra(quijote)
    qj1 = f.ejemplar(quijote, "QJ-0001", ubicacion="N CER qui", valor_reposicion=Decimal("20.50"))
    bib.agregar_ejemplar(qj1)
    ana, luis = f.socio("Ana", documento="12345678Z"), f.socio("Luis")
    bib.registrar_socio(ana)
    bib.registrar_socio(luis)
    bib.prestar(ana, qj1, date(2026, 1, 1))
    bib.reservar(luis, quijote, date(2026, 1, 2))
    bib.devolver(qj1, date(2026, 1, 25), EstadoFisico.DESGASTADO)  # 3 días tarde: 1,50 €; se aparta a Luis.
    bib.aceptar_reserva(luis, qj1, date(2026, 1, 25))
    bib.prestar(luis, qj1, date(2026, 1, 26))  # La recoge.
    bib.pagar_multa(ana, Decimal("1.00"), date(2026, 1, 26))
    informe = bib.informe_completo()
    bib._uow.cerrar()

    otra = _abrir(url)
    assert otra.informe_completo() == informe
    ana2 = otra.socios[0]
    assert ana2 is not ana and ana2.numero_carnet == "000001"
    assert ana2.multas_pendientes == Decimal("0.50")
    copia = otra.obtener_ejemplar("qj-0001")
    assert copia.estado_fisico is EstadoFisico.DESGASTADO and copia.valor_reposicion == Decimal("20.50")
    assert copia.ubicacion == "N CER qui" and copia.seccion is otra.obtener_seccion("n")
    prestamo = otra.prestamo_activo(copia)
    assert prestamo.socio is otra.socios[1]  # Mapa de identidad: el mismo objeto.
    assert [p.multa for p in otra.historico] == [Decimal("1.50"), None]
    assert otra.pagos_de(ana2)[0].importe == Decimal("1.00")


def test_el_dinero_se_guarda_en_centimos(url):
    bib = _abrir(url)
    f.preparar_secciones(bib)
    obra = f.libro()
    bib.agregar_obra(obra)
    bib.agregar_ejemplar(f.ejemplar(obra, "X-1", valor_reposicion=Decimal("45")))
    fila = bib._uow.conexion.execute(select(t.ejemplares.c.valor_reposicion_cent)).scalar_one()
    assert fila == 4500


def test_busqueda_sin_mayusculas_ni_problemas_con_acentos(url):
    bib = _abrir(url)
    bib.agregar_obra(f.libro("Ética para Amador"))
    assert len(bib.buscar_por_titulo("ÉTICA")) == 1
    assert bib.buscar_por_titulo("100%") == ()  # Los comodines de SQL se buscan como texto.


# ===================== Reglas que vigila el esquema =====================
def test_la_base_de_datos_impide_dos_prestamos_abiertos_de_la_misma_copia(url):
    uow = UnidadDeTrabajoSql(crear_motor(url))
    obra = f.libro()
    f.preparar_secciones(uow)
    with uow:
        uow.obras.agregar(obra)
        copia = f.ejemplar(obra, "X-1")
        uow.ejemplares.agregar(copia)
        ana, luis = f.socio("Ana"), f.socio("Luis")
        uow.socios.agregar(ana)
        uow.socios.agregar(luis)
        uow.prestamos.agregar(Prestamo(copia, ana, date(2026, 1, 1)))
    with pytest.raises(IntegrityError):
        with uow:
            uow.prestamos.agregar(Prestamo(copia, luis, date(2026, 1, 2)))
    assert len(uow.prestamos.todos()) == 1


def test_la_base_de_datos_rechaza_un_isbn_repetido(url):
    uow = UnidadDeTrabajoSql(crear_motor(url))
    with uow:
        uow.obras.agregar(f.libro(isbn=f.ISBN_QUIJOTE))
    with pytest.raises(IntegrityError):
        with uow:
            uow.obras.agregar(f.libro(isbn=f.ISBN_QUIJOTE))
    assert len(uow.obras.filtrar(FiltroObras("quijote", CampoBusqueda.TITULO))) == 1


def test_la_migracion_0010_se_deshace_conservando_el_resto_de_puntos(url):
    _con_actividad(url)
    bib = _abrir(url)
    temporada = Temporada(
        "Diciembre 2026",
        date(2026, 12, 1),
        date(2026, 12, 31),
        [Ruta("Ruta", (Reto("Ven", TipoReto.ASISTENCIAS),))],
        premios=(),
    )
    with bib._uow:
        bib._uow.temporadas.agregar(temporada)
        ana = bib.socios[0]
        bib._uow.fidelidad.agregar(
            MovimientoPuntos(ana, date(2026, 12, 11), MotivoPuntos.RUTA, 50, temporada=temporada, casilla=1)
        )
        bib._uow.temporadas.agregar_sello(Sello(ana, temporada, date(2026, 12, 11)))
    bib._uow.cerrar()
    command.downgrade(configuracion_alembic(url), "0009")
    motor = crear_motor(url)
    with motor.connect() as conexion:
        motivos = conexion.execute(text("SELECT motivo FROM movimientos_puntos ORDER BY id")).scalars().all()
        assert motivos == ["DEVOLUCION", "ASISTENCIA", "VALORACION"]
        assert "temporadas" not in inspect(conexion).get_table_names()
    motor.dispose()
    command.upgrade(configuracion_alembic(url), "head")


def test_la_migracion_0011_fecha_las_bajas_y_no_se_deshace_con_anonimizados(tmp_path):
    url = f.url_vacia(tmp_path)
    command.upgrade(configuracion_alembic(url), "0010")
    _registrar_socio_antes_de_0011(url, f.socio("Ana"))
    motor = crear_motor(url)
    with motor.begin() as c:  # Ana, de baja antes de que existiera baja_el.
        c.execute(text("UPDATE socios SET estado = 'BAJA'"))
    motor.dispose()

    command.upgrade(configuracion_alembic(url), "head")
    bib = _abrir(url)
    (ana,) = bib.socios
    assert ana.estado.name == "BAJA" and ana.baja_el is not None  # El día de la migración.
    with bib._uow:
        ana.anonimizar()
    bib._uow.cerrar()
    with pytest.raises(RuntimeError, match="anonimizados"):
        command.downgrade(configuracion_alembic(url), "0010")

    motor = crear_motor(url)
    with motor.begin() as c:  # Un socio anonimizado no puede recuperar datos a medias.
        with pytest.raises(IntegrityError):
            c.execute(text("UPDATE socios SET email = 'ana@ejemplo.es'"))
    motor.dispose()


def test_la_migracion_0012_hace_administradores_a_los_bibliotecarios_que_habia(tmp_path):
    url = f.url_vacia(tmp_path)
    command.upgrade(configuracion_alembic(url), "0011")
    motor = crear_motor(url)
    with motor.begin() as c:  # Una cuenta del personal como se guardaba antes (sin nombre ni rol de administrador).
        c.execute(
            text(
                "INSERT INTO cuentas (email, hash_contrasena, rol, activa, version_sesion) "
                "VALUES ('marta.gil@biblioteca.es', 'hash', 'BIBLIOTECARIO', true, 1)"
            )
        )
    motor.dispose()

    command.upgrade(configuracion_alembic(url), "head")
    uow = UnidadDeTrabajoSql(crear_motor(url))
    (marta,) = uow.cuentas.del_personal()
    assert (marta.nombre, marta.rol.name, marta.debe_cambiar_contrasena) == ("marta.gil", "ADMINISTRADOR", False)
    uow.cerrar()
    uow._motor.dispose()

    motor = crear_motor(url)
    with motor.begin() as c:  # El personal lleva nombre.
        with pytest.raises(IntegrityError):
            c.execute(text("UPDATE cuentas SET nombre = NULL"))
    motor.dispose()

    command.downgrade(configuracion_alembic(url), "0011")
    motor = crear_motor(url)
    with motor.connect() as c:
        assert c.execute(text("SELECT rol FROM cuentas")).scalar_one() == "BIBLIOTECARIO"
        assert "nombre" not in {col["name"] for col in inspect(c).get_columns("cuentas")}
    motor.dispose()
    command.upgrade(configuracion_alembic(url), "head")


def test_la_migracion_0013_crea_el_registro_y_su_plazo(tmp_path):
    url = f.url_vacia(tmp_path)
    command.upgrade(configuracion_alembic(url), "0012")
    motor = crear_motor(url)
    with motor.begin() as c:  # Ajustes de privacidad guardados antes de que existiera el plazo del registro.
        c.execute(
            text("INSERT INTO ajustes_privacidad (id, meses_anonimizar_baja, meses_historial) VALUES (1, 12, 36)")
        )
    motor.dispose()

    command.upgrade(configuracion_alembic(url), "head")
    uow = UnidadDeTrabajoSql(crear_motor(url))
    assert uow.privacidad.ajustes().meses_auditoria == 24
    uow.cerrar()
    uow._motor.dispose()
    motor = crear_motor(url)
    with motor.begin() as c:
        with pytest.raises(IntegrityError):  # La cuenta y su rol van juntos.
            c.execute(
                text(
                    "INSERT INTO auditoria (instante, metodo, ruta, objeto, estado, cuenta_id) "
                    "VALUES (CURRENT_TIMESTAMP, 'POST', '/api/v1/socios', '', 201, 1)"
                )
            )
    motor.dispose()

    command.downgrade(configuracion_alembic(url), "0012")
    motor = crear_motor(url)
    assert "auditoria" not in inspect(motor).get_table_names()
    motor.dispose()
    command.upgrade(configuracion_alembic(url), "head")

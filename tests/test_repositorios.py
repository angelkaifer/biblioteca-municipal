"""Contrato de los repositorios y de la unidad de trabajo.

Las mismas pruebas se pasan a cada almacén (parámetro de la fixture `uow`): memoria y la base
SQL elegida con --almacen (SQLite, o Postgres con ``--almacen postgres``). Así cualquier
implementación demuestra que se comporta igual que la de memoria.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import AvisoReserva, Biblioteca, Documento, EstadoFisico, Pago, Prestamo, UnidadDeTrabajoEnMemoria
from biblioteca.aplicacion.puertos import CampoBusqueda, FiltroObras, UnidadDeTrabajo
from biblioteca.dominio.cuentas import CodigoAcceso, Cuenta, Rol


@pytest.fixture(params=["memoria", "sql"])
def uow(request):
    """Unidad de trabajo vacía de cada almacén."""
    if request.param == "memoria":
        yield UnidadDeTrabajoEnMemoria()
    else:
        uow = f.uow_sql()
        yield uow
        uow.cerrar()


@pytest.fixture
def datos(uow):
    """Dos obras, tres copias (en la sección N) y dos socios ya guardados."""
    f.preparar_secciones(uow)
    with uow:
        quijote = f.libro(subtitulo="Primera parte")
        muy = f.revista(materias=["Divulgación"])
        uow.obras.agregar(quijote)
        uow.obras.agregar(muy)
        qj1, qj2, muy1 = f.ejemplar(quijote, "QJ-1"), f.ejemplar(quijote, "QJ-2"), f.ejemplar(muy, "MI-1")
        for e in (qj1, qj2, muy1):
            uow.ejemplares.agregar(e)
        ana, luis = f.socio("Ana", documento="12345678Z"), f.socio("Luis")
        uow.socios.agregar(ana)
        uow.socios.agregar(luis)
    return quijote, muy, qj1, qj2, muy1, ana, luis


def test_cumple_el_protocolo(uow):
    assert isinstance(uow, UnidadDeTrabajo)


# ===================== Obras =====================
def test_obras_reciben_ids_correlativos_y_se_recuperan(uow, datos):
    quijote, muy, *_ = datos
    assert (quijote.id, muy.id) == (1, 2)
    assert uow.obras.obtener(1) is quijote
    assert uow.obras.obtener(99) is None
    assert uow.obras.todas() == (quijote, muy)


def test_obra_ya_guardada_no_se_agrega_otra_vez(uow, datos):
    with pytest.raises(ValueError, match="ya está guardado con el id 1"):
        uow.obras.agregar(datos[0])


@pytest.mark.parametrize(
    ("texto", "en", "esperado"),
    [("QUIJOTE", CampoBusqueda.TITULO, "quijote"), ("primera", CampoBusqueda.TITULO, "quijote"),
     ("cervantes", CampoBusqueda.AUTOR, "quijote"), ("divulg", CampoBusqueda.MATERIA, "muy"),
     ("nada", CampoBusqueda.TITULO, None)],
)
def test_buscar_obras(uow, datos, texto, en, esperado):
    quijote, muy, *_ = datos
    assert uow.obras.filtrar(FiltroObras(texto, en)) == ({"quijote": (quijote,), "muy": (muy,), None: ()}[esperado])


def test_filtrar_en_todo_por_tipo_y_en_orden_inverso(uow, datos):
    quijote, muy, *_ = datos
    # "Cervantes" es autor del Quijote; "divulg" es materia de la revista: TODO encuentra las dos.
    assert uow.obras.filtrar(FiltroObras("cervantes")) == (quijote,)
    assert uow.obras.filtrar(FiltroObras("divulg")) == (muy,)
    assert uow.obras.filtrar(FiltroObras(tipo="revista")) == (muy,)
    assert uow.obras.filtrar(FiltroObras(recientes_primero=True)) == (muy, quijote)
    assert uow.obras.filtrar(FiltroObras(recientes_primero=True), 1, 1) == (quijote,)
    assert uow.obras.contar_filtradas(FiltroObras(tipo="libro")) == 1


def test_solo_disponibles_sigue_la_situacion_de_las_copias(uow, datos):
    quijote, muy, qj1, qj2, muy1, ana, luis = datos
    solo_libres = FiltroObras(solo_disponibles=True)
    assert uow.obras.filtrar(solo_libres) == (quijote, muy)
    with uow:  # Revista: su única copia, prestada. Quijote: una prestada y otra apartada.
        uow.prestamos.agregar(Prestamo(muy1, ana, date(2026, 3, 1)))
        uow.prestamos.agregar(Prestamo(qj1, luis, date(2026, 3, 1)))
        uow.avisos.agregar(AvisoReserva(qj2, ana, date(2026, 3, 2), "Prueba"))
    assert uow.obras.filtrar(solo_libres) == () and uow.obras.contar_filtradas(solo_libres) == 0
    with uow:
        uow.avisos.quitar("QJ-2")
    assert uow.obras.filtrar(solo_libres) == (quijote,)
    with uow:  # Una copia dañada no se puede llevar: tampoco cuenta.
        qj2.estado_fisico = EstadoFisico.DANADO
    assert uow.obras.filtrar(solo_libres) == ()


# ===================== Ejemplares =====================
def test_ejemplares_por_codigo_y_por_obra(uow, datos):
    quijote, muy, qj1, qj2, muy1, *_ = datos
    assert uow.ejemplares.obtener("QJ-1") is qj1
    assert uow.ejemplares.obtener("XX") is None
    assert uow.ejemplares.de_obra(quijote.id) == (qj1, qj2)
    assert uow.ejemplares.todos() == (muy1, qj1, qj2)  # Por código de barras.


def test_secciones_por_codigo_en_su_orden_y_copias_de_cada_una(uow, datos):
    *_, qj1, qj2, muy1, _, _ = datos
    n, r, dvd = (f.SECCIONES[c] for c in ("N", "R", "DVD"))
    assert uow.secciones.obtener("N") is n and uow.secciones.obtener("X") is None
    assert uow.secciones.todas() == (n, r, dvd)  # orden 0, 1, 2
    with uow:
        n.orden = 5  # Se guarda al confirmar, como cualquier cambio de un objeto cargado.
        r.retirar()
        qj2.dar_de_baja()
        muy1.seccion = dvd
    assert uow.secciones.todas() == (r, dvd, n)
    assert not uow.secciones.obtener("R").activa
    assert uow.ejemplares.copias_por_seccion() == {"N": 1, "DVD": 1}  # QJ-2 de baja no cuenta.


# ===================== Socios =====================
def test_socios_por_id_y_por_documento(uow, datos):
    *_, ana, luis = datos
    assert (ana.id, luis.id) == (1, 2)
    assert uow.socios.obtener(2) is luis
    assert uow.socios.obtener(99) is None
    assert uow.socios.por_documento(Documento("12345678Z")) is ana
    assert uow.socios.por_documento(Documento("00000023T")) is None
    assert uow.socios.todos() == (ana, luis)


# ===================== Préstamos =====================
def test_prestamos_activos_y_cerrados(uow, datos):
    _, _, qj1, qj2, _, ana, luis = datos
    p1, p2 = Prestamo(qj1, ana, date(2026, 1, 1)), Prestamo(qj2, luis, date(2026, 1, 2))
    with uow:
        uow.prestamos.agregar(p1)
        uow.prestamos.agregar(p2)
    assert uow.prestamos.activo_de("QJ-1") is p1
    assert uow.prestamos.activos_de(ana.id) == (p1,)
    p1.cerrar(date(2026, 1, 5))
    assert uow.prestamos.activo_de("QJ-1") is None
    assert uow.prestamos.activos() == (p2,)
    assert uow.prestamos.activos_de(ana.id) == ()
    assert uow.prestamos.todos() == (p1, p2)


# ===================== Listas de espera =====================
def test_cola_en_orden_de_llegada(uow, datos):
    quijote, muy, *_, ana, luis = datos
    with uow:
        assert uow.esperas.poner(quijote.id, ana) == 1
        assert uow.esperas.poner(quijote.id, luis) == 2
    assert uow.esperas.en_cola(quijote.id) == (ana, luis)
    assert uow.esperas.en_cola(muy.id) == ()
    with uow:
        uow.esperas.quitar(quijote.id, ana)
    assert uow.esperas.sacar_primero(quijote.id) is luis
    assert uow.esperas.sacar_primero(quijote.id) is None
    assert uow.esperas.en_cola(quijote.id) == ()


# ===================== Avisos =====================
def test_avisos_por_copia_y_por_socio(uow, datos):
    _, _, qj1, qj2, _, ana, luis = datos
    a1 = AvisoReserva(qj1, ana, date(2026, 1, 1), "Tiene multas")
    a2 = AvisoReserva(qj2, luis, date(2026, 1, 1), "Carnet caducado")
    with uow:
        uow.avisos.agregar(a1)
        uow.avisos.agregar(a2)
    assert uow.avisos.de_ejemplar("QJ-1") is a1
    assert uow.avisos.de_socio(luis.id) == (a2,)
    with uow:
        uow.avisos.quitar("QJ-1")
    assert uow.avisos.de_ejemplar("QJ-1") is None
    assert uow.avisos.todos() == (a2,)


# ===================== Pagos =====================
def test_pagos_por_socio(uow, datos):
    *_, ana, luis = datos
    p1, p2 = Pago(ana, Decimal("1"), date(2026, 1, 1), "Multa"), Pago(luis, Decimal("2"), date(2026, 1, 2), "Multa")
    with uow:
        uow.pagos.agregar(p1)
        uow.pagos.agregar(p2)
    assert uow.pagos.todos() == (p1, p2)
    assert uow.pagos.de_socio(ana.id) == (p1,)


# ===================== Unidad de trabajo =====================
def test_un_error_deshace_todo_lo_de_la_transaccion(uow, datos):
    quijote, *_, ana, luis = datos
    with pytest.raises(RuntimeError):
        with uow:
            uow.obras.agregar(f.libro("Otro", isbn="979-10-90636-07-1"))
            uow.esperas.poner(quijote.id, ana)
            uow.pagos.agregar(Pago(ana, Decimal("1"), date(2026, 1, 1), "Multa"))
            raise RuntimeError("fallo a mitad")
    assert len(uow.obras.todas()) == 2
    assert uow.esperas.en_cola(quijote.id) == ()
    assert uow.pagos.todos() == ()


def test_bloques_anidados_se_confirman_con_el_exterior(uow, datos):
    quijote, *_, ana, luis = datos
    with pytest.raises(RuntimeError):
        with uow:
            with uow:
                uow.esperas.poner(quijote.id, ana)
            raise RuntimeError("fallo después del bloque interior")
    assert uow.esperas.en_cola(quijote.id) == ()


def test_confirmar_guarda_aunque_luego_falle(uow, datos):
    quijote, *_, ana, luis = datos
    with pytest.raises(RuntimeError):
        with uow:
            uow.esperas.poner(quijote.id, ana)
            uow.confirmar()
            raise RuntimeError("fallo tras confirmar")
    assert uow.esperas.en_cola(quijote.id) == (ana,)


# ===================== Biblioteca y almacén =====================
@pytest.mark.parametrize("uow_malo", [None, "memoria", object()])
def test_biblioteca_exige_unidad_de_trabajo(uow_malo):
    with pytest.raises(TypeError, match="unidad de trabajo"):
        Biblioteca("B", "Madrid", uow=uow_malo)


def test_biblioteca_trabaja_sobre_el_almacen_que_recibe(uow):
    bib = Biblioteca("B", "Madrid", uow=uow)
    obra = f.libro()
    bib.agregar_obra(obra)
    assert uow.obras.todas() == (obra,)


def test_lo_de_otra_biblioteca_no_vale_aunque_tenga_el_mismo_id():
    a, b = f.biblioteca(), f.biblioteca()
    obra_a, obra_b = f.libro(), f.libro()
    a.agregar_obra(obra_a)
    b.agregar_obra(obra_b)
    assert obra_a.id == obra_b.id == 1
    with pytest.raises(ValueError, match="no pertenece al catálogo"):
        b.ejemplares_de(obra_a)


# ===================== Códigos de acceso =====================
def test_codigos_de_acceso_abiertos_y_cambios_guardados(uow, datos):
    *_, ana, luis = datos
    ahora = datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc)
    with uow:
        marta = Cuenta("marta@biblioteca.es", "hash", Rol.BIBLIOTECARIO)
        uow.cuentas.agregar(marta)
        viejo, nuevo = CodigoAcceso(ana, "hash-1", ahora, creado_por=marta), CodigoAcceso(ana, "hash-2", ahora)
        uow.codigos_acceso.agregar(viejo)
        uow.codigos_acceso.agregar(nuevo)
        uow.codigos_acceso.agregar(CodigoAcceso(luis, "hash-3", ahora))
    assert (viejo.id, nuevo.id) == (1, 2)
    assert uow.codigos_acceso.abiertos_de(ana.id) == (nuevo, viejo)  # El más reciente primero.
    with uow:
        viejo.anular()
        nuevo.usar(ahora + timedelta(hours=1))
    assert uow.codigos_acceso.abiertos_de(ana.id) == ()
    assert len(uow.codigos_acceso.abiertos_de(luis.id)) == 1


def test_codigo_de_acceso_releido_de_la_base_de_datos(uow, datos):
    if isinstance(uow, UnidadDeTrabajoEnMemoria):
        pytest.skip("Solo tiene sentido releer en un almacén SQL")
    *_, ana, _ = datos
    madrid = timezone(timedelta(hours=1))
    with uow:
        uow.codigos_acceso.agregar(CodigoAcceso(ana, "hash-1", datetime(2026, 3, 10, 10, 0, tzinfo=madrid)))
    otra = f.UnidadDeTrabajoSql(uow._motor)  # Otra conexión: lee de la base de datos.
    try:
        (codigo,) = otra.codigos_acceso.abiertos_de(ana.id)
        assert codigo.creado == datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc)
        assert codigo.caduca == datetime(2026, 3, 13, 9, 0, tzinfo=timezone.utc)
        assert codigo.socio.id == ana.id and codigo.creado_por is None and codigo.vigente(codigo.creado)
    finally:
        otra.cerrar()

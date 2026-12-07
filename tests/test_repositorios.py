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
from biblioteca.dominio.notificaciones import Canal, EstadoAviso, Notificacion, SuscripcionPush, TipoAviso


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
    [
        ("QUIJOTE", CampoBusqueda.TITULO, "quijote"),
        ("primera", CampoBusqueda.TITULO, "quijote"),
        ("cervantes", CampoBusqueda.AUTOR, "quijote"),
        ("divulg", CampoBusqueda.MATERIA, "muy"),
        ("nada", CampoBusqueda.TITULO, None),
    ],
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
        uow.avisos.agregar(AvisoReserva(qj2, ana, date(2026, 3, 2), dias_para_aceptar=3))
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
    a1 = AvisoReserva(qj1, ana, date(2026, 1, 1), dias_para_aceptar=3)
    a2 = AvisoReserva(qj2, luis, date(2026, 1, 1), dias_para_aceptar=3)
    with uow:
        uow.avisos.agregar(a1)
        uow.avisos.agregar(a2)
    assert uow.avisos.de_ejemplar("QJ-1") is a1
    assert uow.avisos.de_socio(luis.id) == (a2,)
    with uow:
        uow.avisos.quitar("QJ-1")
    assert uow.avisos.de_ejemplar("QJ-1") is None
    assert uow.avisos.todos() == (a2,)


def test_aceptar_un_aviso_lo_sustituye(uow, datos):
    _, _, qj1, _, _, ana, _ = datos
    aviso = AvisoReserva(qj1, ana, date(2026, 1, 1), dias_para_aceptar=3)
    with uow:
        uow.avisos.agregar(aviso)
    aceptado = aviso.aceptar(date(2026, 1, 2), 3)
    with uow:
        uow.avisos.quitar("QJ-1")
        uow.avisos.agregar(aceptado)
    assert uow.avisos.de_ejemplar("QJ-1") is aceptado
    assert (aceptado.aceptado_el, aceptado.fecha_limite) == (date(2026, 1, 2), date(2026, 1, 5))


def test_aviso_aceptado_y_plazos_releidos(uow, datos):
    if isinstance(uow, UnidadDeTrabajoEnMemoria):
        pytest.skip("Solo tiene sentido releer en un almacén SQL")
    _, _, qj1, _, _, ana, _ = datos
    aceptado = AvisoReserva(qj1, ana, date(2026, 1, 1), dias_para_aceptar=3).aceptar(date(2026, 1, 3), 4)
    with uow:
        uow.avisos.agregar(aceptado)
        uow.avisos.ajustes().editar(dias_para_aceptar=5)
    otra = f.UnidadDeTrabajoSql(uow._motor)
    try:
        leido = otra.avisos.de_ejemplar("QJ-1")
        assert (leido.fecha, leido.aceptado_el, leido.fecha_limite) == (
            date(2026, 1, 1),
            date(2026, 1, 3),
            date(2026, 1, 7),
        )
        assert (otra.avisos.ajustes().dias_para_aceptar, otra.avisos.ajustes().dias_para_recoger) == (5, 3)
    finally:
        otra.cerrar()


def test_plazos_de_la_lista_de_espera(uow):
    ajustes = uow.avisos.ajustes()
    assert (ajustes.dias_para_aceptar, ajustes.dias_para_recoger) == (3, 3)
    with uow:
        uow.avisos.ajustes().editar(dias_para_aceptar=2)
    assert uow.avisos.ajustes().dias_para_aceptar == 2
    with uow:
        uow.avisos.ajustes().editar(dias_para_recoger=7)  # Ya guardados: se actualizan.
    assert (uow.avisos.ajustes().dias_para_aceptar, uow.avisos.ajustes().dias_para_recoger) == (2, 7)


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


# ===================== Avisos =====================
INSTANTE = datetime(2026, 12, 20, 8, 30, tzinfo=timezone.utc)


def _notificacion(socio, clave, creada=INSTANTE, canal=Canal.EMAIL):
    return Notificacion(
        socio,
        TipoAviso.VENCE_PRONTO,
        canal,
        clave,
        {"titulo": "El Quijote", "_copia": "QJ-1"},
        "socio@ejemplo.es",
        creada,
    )


def test_notificaciones_clave_unica_y_pendientes_por_hora(uow, datos):
    *_, ana, luis = datos
    with uow:
        primera = _notificacion(ana, "a:email", INSTANTE + timedelta(minutes=5))
        segunda = _notificacion(luis, "b:email")
        uow.notificaciones.agregar(primera)
        uow.notificaciones.agregar(segunda)
    assert (primera.id, segunda.id) == (1, 2)
    assert uow.notificaciones.existe("a:email") and not uow.notificaciones.existe("c:email")
    with pytest.raises(ValueError, match="ya está apuntado"):
        with uow:
            uow.notificaciones.agregar(_notificacion(ana, "a:email"))
    assert uow.notificaciones.obtener(1) is primera and uow.notificaciones.obtener(9) is None
    # Pendientes: las que ya tocan, por hora de intento.
    assert uow.notificaciones.pendientes(INSTANTE, 10) == (segunda,)
    assert uow.notificaciones.pendientes(INSTANTE + timedelta(hours=1), 10) == (segunda, primera)
    assert uow.notificaciones.pendientes(INSTANTE + timedelta(hours=1), 1) == (segunda,)
    with uow:
        segunda.marcar_enviada(INSTANTE)
    assert uow.notificaciones.pendientes(INSTANTE + timedelta(hours=1), 10) == (primera,)


def test_notificaciones_listar_contar_y_borrar_antiguas(uow, datos):
    *_, ana, luis = datos
    with uow:
        vieja = _notificacion(ana, "vieja:email", INSTANTE - timedelta(days=400))
        vieja_pendiente = _notificacion(ana, "pendiente:email", INSTANTE - timedelta(days=400))
        nueva = _notificacion(luis, "nueva:email")
        for n in (vieja, vieja_pendiente, nueva):
            uow.notificaciones.agregar(n)
        vieja.marcar_enviada(INSTANTE - timedelta(days=400))
    assert uow.notificaciones.listar() == (nueva, vieja_pendiente, vieja)  # La última apuntada primero.
    assert uow.notificaciones.listar(id_socio=ana.id, limite=1) == (vieja_pendiente,)
    assert uow.notificaciones.listar(estado=EstadoAviso.ENVIADA) == (vieja,)
    assert uow.notificaciones.listar(desde=1) == (vieja_pendiente, vieja)
    assert uow.notificaciones.contar() == 3 and uow.notificaciones.contar(EstadoAviso.PENDIENTE) == 2
    assert uow.notificaciones.contar(creadas_desde=INSTANTE - timedelta(days=1)) == 1
    with uow:
        assert uow.notificaciones.borrar_anteriores(INSTANTE - timedelta(days=30)) == 1  # La pendiente se queda.
    assert uow.notificaciones.listar() == (nueva, vieja_pendiente)


def test_notificacion_releida_de_la_base_de_datos(uow, datos):
    if isinstance(uow, UnidadDeTrabajoEnMemoria):
        pytest.skip("Solo tiene sentido releer en un almacén SQL")
    *_, ana, _ = datos
    with uow:
        n = _notificacion(ana, "a:email")
        uow.notificaciones.agregar(n)
        n.anotar_fallo("Servidor caído", INSTANTE)
    otra = f.UnidadDeTrabajoSql(uow._motor)
    try:
        leida = otra.notificaciones.obtener(n.id)
        assert leida.datos == {"titulo": "El Quijote", "_copia": "QJ-1"} and leida.socio.id == ana.id
        assert (leida.estado, leida.intentos, leida.ultimo_error) == (EstadoAviso.PENDIENTE, 1, "Servidor caído")
        assert leida.proximo_intento == INSTANTE + timedelta(minutes=1) and leida.creada == INSTANTE
    finally:
        otra.cerrar()


def test_ajustes_y_plantillas_de_avisos(uow, datos):
    assert not uow.config_avisos.ajustes().activo
    with uow:
        ajustes = uow.config_avisos.ajustes()
        ajustes.activar(date(2026, 12, 1))
        ajustes.editar(hora_envio=8, pie="Biblioteca del barrio")
    assert uow.config_avisos.ajustes() is ajustes
    assert not uow.config_avisos.personalizada(TipoAviso.CARGO)
    with uow:
        plantilla = uow.config_avisos.plantilla(TipoAviso.CARGO)
        plantilla.editar(asunto="Cargo de {importe}")
        uow.config_avisos.guardar_plantilla(plantilla)
    with uow:
        plantilla.editar(activa=False)  # Ya guardada: el cambio se guarda solo.
    assert uow.config_avisos.personalizada(TipoAviso.CARGO)
    if not isinstance(uow, UnidadDeTrabajoEnMemoria):
        otra = f.UnidadDeTrabajoSql(uow._motor)
        try:
            leidos = otra.config_avisos.ajustes()
            assert (leidos.activo, leidos.activo_desde, leidos.hora_envio, leidos.pie) == (
                True,
                date(2026, 12, 1),
                8,
                "Biblioteca del barrio",
            )
            leida = otra.config_avisos.plantilla(TipoAviso.CARGO)
            assert (leida.asunto, leida.activa) == ("Cargo de {importe}", False)
        finally:
            otra.cerrar()
    with uow:
        uow.config_avisos.restaurar_plantilla(TipoAviso.CARGO)
    assert not uow.config_avisos.personalizada(TipoAviso.CARGO)
    assert uow.config_avisos.plantilla(TipoAviso.CARGO).asunto == "Cargo de {importe} por «{titulo}»"


def test_suscripciones_push(uow, datos):
    *_, ana, luis = datos
    with uow:
        movil = SuscripcionPush(ana, "https://push.es/1", "BN", "au", "Android", INSTANTE)
        tablet = SuscripcionPush(ana, "https://push.es/2", "BN", "au", "iPad", INSTANTE)
        uow.suscripciones_push.agregar(movil)
        uow.suscripciones_push.agregar(tablet)
    assert uow.suscripciones_push.de_socio(ana.id) == (movil, tablet)
    assert uow.suscripciones_push.de_socio(luis.id) == ()
    assert uow.suscripciones_push.por_endpoint("https://push.es/2") is tablet
    with pytest.raises(ValueError, match="dispositivo"):
        with uow:
            uow.suscripciones_push.agregar(SuscripcionPush(luis, "https://push.es/1", "BN", "au", "Otro", INSTANTE))
    with uow:
        uow.suscripciones_push.quitar(movil)
    assert uow.suscripciones_push.de_socio(ana.id) == (tablet,)
    assert uow.suscripciones_push.por_endpoint("https://push.es/1") is None


def test_prestamos_devueltos_desde(uow, datos):
    _, _, qj1, qj2, _, ana, luis = datos
    with uow:
        antiguo = Prestamo(qj1, ana, date(2026, 11, 1))
        reciente = Prestamo(qj2, luis, date(2026, 11, 20))
        uow.prestamos.agregar(antiguo)
        uow.prestamos.agregar(reciente)
        antiguo.cerrar(date(2026, 11, 30))
        reciente.cerrar(date(2026, 12, 2))
    assert uow.prestamos.devueltos_desde(date(2026, 12, 1)) == (reciente,)
    assert not antiguo.desde_lista
    assert uow.prestamos.devueltos_desde(date(2026, 11, 30)) == (antiguo, reciente)


def test_prestamo_desde_la_lista_releido(uow, datos):
    if isinstance(uow, UnidadDeTrabajoEnMemoria):
        pytest.skip("Solo tiene sentido releer en un almacén SQL")
    _, _, qj1, _, _, ana, _ = datos
    with uow:
        uow.prestamos.agregar(Prestamo(qj1, ana, date(2026, 12, 1), desde_lista=True))
    otra = f.UnidadDeTrabajoSql(uow._motor)
    try:
        assert otra.prestamos.activo_de("QJ-1").desde_lista
    finally:
        otra.cerrar()

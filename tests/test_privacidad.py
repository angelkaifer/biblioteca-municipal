"""Protección de datos: tutor de los menores, anonimización, plazos de conservación y exportación.

Fechas calculadas a mano con hoy = lunes 07/12/2026 y los plazos de fábrica (12 meses para
anonimizar tras la baja, 36 de historial):
- Se anonimiza a quien se dio de baja el 07/12/2025 o antes (el 08/12/2025 aún no).
- Se desligan los préstamos devueltos antes del 07/12/2023 (el devuelto ese día se queda).
- Se borran los códigos de acceso que caducaron antes del 07/11/2026 a las 00:00 en Madrid
  (30 días). Un código vale 72 horas.
- Con 2 años de carnet caducado: baja hoy si caducó el 07/12/2024 o antes; el que caducó el
  08/12/2024 recibe el aviso (le toca mañana, dentro de los 30 días).
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

import fabricas as f
from biblioteca.aplicacion.actividades import ServicioActividades
from biblioteca.aplicacion.avisos import ServicioAvisos
from biblioteca.aplicacion.cuentas import ServicioCuentas
from biblioteca.aplicacion.privacidad import ServicioPrivacidad
from biblioteca.dominio.contacto import Contacto
from biblioteca.dominio.errores import ReglaIncumplida
from biblioteca.dominio.notificaciones import Canal, Notificacion, TipoAviso
from biblioteca.dominio.privacidad import TEXTO_INFORMATIVO_POR_DEFECTO, AjustesPrivacidad
from biblioteca.dominio.socios import NOMBRE_ANONIMO, EstadoSocio, Socio, TipoSocio, Tutor
from biblioteca.infraestructura.canales import CanalEnMemoria
from biblioteca.infraestructura.memoria import UnidadDeTrabajoEnMemoria

MADRID = ZoneInfo("Europe/Madrid")
HOY = date(2026, 12, 7)
ANTIGUO = date(2015, 1, 1)  # Alta de los socios con historia; carnet hasta 2031.


def a_las(dia: date, hora: int = 10) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, tzinfo=MADRID)


def veterano(nombre: str, nacimiento: date = date(1990, 5, 14), **extra) -> Socio:
    datos = {"fecha_alta": ANTIGUO, "caducidad_carnet": date(2031, 1, 1)} | extra
    return f.socio(nombre, nacimiento=nacimiento, **datos)


@pytest.fixture
def priv(esc):
    return ServicioPrivacidad(esc.bib._uow, esc.bib)


def releer(bib):
    """Otra unidad de trabajo sobre la misma base (solo SQL), para ver lo que de verdad se guardó."""
    return f.UnidadDeTrabajoSql(bib._uow._motor)


# ===================== Dominio: tutor y anonimización =====================
def test_tutor_valida_y_recibe_los_avisos_del_menor():
    with pytest.raises(ValueError):
        Tutor("  ", f.dni(), "Madre")
    with pytest.raises(ValueError):
        Tutor("Marta Gil", "12345678A", "Madre")  # Letra incorrecta.
    with pytest.raises(TypeError):
        Tutor("Marta Gil", f.dni(), "Madre", contacto="marta@ejemplo.es")
    tutora = Tutor("Marta Gil", f.dni(), "Madre", Contacto("marta@ejemplo.es"))
    nina = f.socio("Lucía", nacimiento=date(2016, 3, 1), tutor=tutora)
    assert nina.contacto_avisos(HOY).email == nina.email_avisos(HOY) == "marta@ejemplo.es"
    # Con 14 años cumplidos (01/03/2030) los avisos vuelven a su propio email.
    assert nina.contacto_avisos(date(2030, 3, 1)).email == "socio@ejemplo.es"
    sin_email = f.socio("Pablo", nacimiento=date(2016, 3, 1), tutor=Tutor("Luis Gil", f.dni(), "Padre"))
    assert sin_email.contacto_avisos(HOY).email == "socio@ejemplo.es"
    assert not nina.necesita_tutor(HOY)
    assert f.socio("Hugo", nacimiento=date(2016, 3, 1), tutor=None).necesita_tutor(HOY)
    assert not f.socio("Ana").necesita_tutor(HOY)


def test_anonimizar_borra_lo_personal_y_conserva_el_tramo():
    socio = veterano("Leo", nacimiento=date(2014, 1, 10), tutor=f.tutor())
    socio.asignar_id(42)
    with pytest.raises(ReglaIncumplida, match="de baja"):
        socio.anonimizar(HOY)
    socio.dar_de_baja(date(2025, 6, 1))
    socio.cargar_multa(Decimal("1.50"))
    with pytest.raises(ReglaIncumplida, match="1,50"):
        socio.anonimizar(HOY)
    socio.abonar(Decimal("1.50"))
    socio.anonimizar(HOY)  # Tiene 12 años: se queda como Infantil para siempre.
    assert (socio.nombre, socio.apellidos, socio.numero_carnet) == (NOMBRE_ANONIMO, "nº 000042", "000042")
    assert (socio.documento, socio.fecha_nacimiento, socio.contacto, socio.tutor) == (None, None, None, None)
    assert socio.tipo(date(2040, 1, 1)) is TipoSocio.INFANTIL
    assert (socio.estado, socio.baja_el, socio.anonimizado_el) == (EstadoSocio.BAJA, date(2025, 6, 1), HOY)
    assert socio.contacto_avisos() is None and not socio.recordatorios and not socio.es_lector_anonimo
    with pytest.raises(ReglaIncumplida, match="no tiene email"):
        socio.email_avisos()
    with pytest.raises(ReglaIncumplida, match="anonimizado"):
        socio.contacto = f.contacto()
    with pytest.raises(ReglaIncumplida, match="anonimizado"):
        socio.edad()
    with pytest.raises(ReglaIncumplida, match="ya está anonimizado"):
        socio.anonimizar(HOY)
    lector = Socio.lector_anonimo(TipoSocio.MAYOR, HOY)
    assert lector.es_lector_anonimo and lector.apellidos == "Mayor" and lector.tipo() is TipoSocio.MAYOR


# ===================== Dominio: plazos =====================
def test_fechas_de_corte_calculadas_a_mano():
    ajustes = AjustesPrivacidad(anios_carnet_caducado=2)
    assert ajustes.baja_anterior_a(HOY) == date(2025, 12, 7)
    assert ajustes.historial_anterior_a(HOY) == date(2023, 12, 7)
    assert ajustes.caducidad_para_baja(HOY) == date(2024, 12, 7)
    assert ajustes.baja_prevista(date(2024, 12, 8)) == date(2026, 12, 8)
    ajustes.editar(meses_anonimizar_baja=0, meses_historial=None, anios_carnet_caducado=None)
    assert ajustes.baja_anterior_a(HOY) == date(2026, 12, 6)  # 0 meses: la baja de ayer o antes.
    assert ajustes.historial_anterior_a(HOY) is None and ajustes.caducidad_para_baja(HOY) is None
    assert ajustes.texto == TEXTO_INFORMATIVO_POR_DEFECTO
    assert ajustes.toca_aplicar(HOY)
    ajustes.anotar_ejecucion(HOY)
    assert not ajustes.toca_aplicar(HOY) and ajustes.toca_aplicar(HOY + timedelta(days=1))


@pytest.mark.parametrize(
    "cambio",
    [
        {"meses_anonimizar_baja": 73},
        {"meses_anonimizar_baja": -1},
        {"meses_historial": 11},
        {"meses_historial": 241},
        {"anios_carnet_caducado": 0},
        {"texto_informativo": " "},
        {"contacto_dpd": "x" * 301},
    ],
)
def test_plazos_fuera_de_margen(cambio):
    with pytest.raises(ValueError):
        AjustesPrivacidad().editar(**cambio)


# ===================== Alta de menores =====================
def test_un_menor_de_14_no_se_inscribe_sin_tutor_ni_se_le_quita(esc):
    with pytest.raises(ReglaIncumplida, match="menos de 14"):
        esc.bib.registrar_socio(f.socio("Hugo", nacimiento=date(2016, 3, 1), tutor=None))
    leo = f.socio("Leo", nacimiento=date(2016, 3, 1))
    esc.bib.registrar_socio(leo)
    with pytest.raises(ReglaIncumplida, match="quitar el tutor"):
        esc.bib.modificar_socio(leo, tutor=None)
    esc.bib.modificar_socio(leo, tutor=f.tutor("Juan Pérez", "Padre", None))
    assert leo.tutor.nombre == "Juan Pérez" and leo.tutor.contacto is None
    esc.bib.modificar_socio(esc.ana, tutor=f.tutor())  # Un adulto puede tenerlo (p. ej. tutela legal).


def test_tutor_releido_de_la_base_de_datos(esc):
    if isinstance(esc.bib._uow, UnidadDeTrabajoEnMemoria):
        pytest.skip("Solo tiene sentido releer en un almacén SQL")
    leo = f.socio(
        "Leo",
        nacimiento=date(2016, 3, 1),
        tutor=Tutor("Marta Gil", "20000000M", "Madre", Contacto("marta@ejemplo.es", "600 777 888")),
    )
    esc.bib.registrar_socio(leo)
    otra = releer(esc.bib)
    leido = otra.socios.obtener(leo.id).tutor
    assert (leido.nombre, str(leido.documento), leido.relacion, leido.contacto.email, leido.contacto.telefono) == (
        "Marta Gil",
        "20000000M",
        "Madre",
        "marta@ejemplo.es",
        "600777888",
    )
    otra.cerrar()


# ===================== Anonimizar a petición =====================
@pytest.fixture
def con_rastros(esc):
    """Ana con un préstamo devuelto, un pago, cuenta, código, aviso, dispositivo, puntos y una valoración."""
    bib, uow = esc.bib, esc.bib._uow
    bib.prestar(esc.ana, esc.qj1, HOY - timedelta(days=30))
    bib.devolver(esc.qj1, HOY - timedelta(days=10))  # A tiempo: 10 puntos de devolución.
    bib.prestar(esc.ana, esc.qj2, HOY - timedelta(days=40))
    bib.devolver(esc.qj2, HOY - timedelta(days=2))  # 38 días: 17 tarde, 8,50 € de cargo.
    bib.pagar_multa(esc.ana, Decimal("8.50"), HOY - timedelta(days=2))
    cuentas = ServicioCuentas(uow, f.CifradorFalso())
    cuentas.crear_cuenta_socio(esc.ana, "clave-segura-1", "ana@ejemplo.es")
    cuentas.dar_codigo_acceso(esc.ana, ahora=a_las(HOY - timedelta(days=1)))
    with uow:
        uow.notificaciones.agregar(
            Notificacion(
                esc.ana,
                TipoAviso.CARGO,
                Canal.EMAIL,
                "cargo:ana:email",
                {"nombre": "Ana"},
                "socio@ejemplo.es",
                a_las(HOY - timedelta(days=2)),
            )
        )
    avisos = ServicioAvisos(uow, {}, nombre_biblioteca="Biblioteca del barrio", url_publica="https://b.es")
    avisos.suscribir(
        esc.ana, "https://push.ejemplo.es/ana", "p256dh-ana", "auth-ana", "Móvil de Ana", a_las(HOY - timedelta(days=3))
    )
    act = ServicioActividades(uow)
    dia = HOY - timedelta(days=3)
    taller = act.crear("Taller de encuadernación", "Taller", a_las(dia, 17), a_las(dia, 19), "Sala 1")
    act.inscribir(taller, esc.ana, a_las(dia - timedelta(days=5)))
    act.marcar_asistencia(taller, esc.ana, True, a_las(dia, 17))
    act.valorar(taller, esc.ana, 4, "Me encantó, gracias a Rosa", a_las(dia, 20))
    return taller


def test_anonimizar_a_peticion_borra_rastros_y_conserva_la_historia(esc, priv, con_rastros):
    bib, uow, ana = esc.bib, esc.bib._uow, esc.ana
    assert len(bib.movimientos_de(ana)) == 3  # Devolución a tiempo + asistencia + valoración.
    priv.anonimizar(ana, HOY)
    assert ana.anonimizado and ana.estado is EstadoSocio.BAJA and ana.baja_el == HOY
    assert ana not in bib.socios and bib._uow.socios.contar() == 2
    # Préstamos y pagos siguen (estadísticas y contabilidad), ya sin nombre.
    assert [p.socio.nombre for p in uow.prestamos.de_socio(ana.id)] == [NOMBRE_ANONIMO] * 2
    assert [p.importe for p in uow.pagos.de_socio(ana.id)] == [Decimal("8.50")]
    # Lo que solo le servía a ella, fuera; la valoración se queda sin comentario.
    assert uow.cuentas.de_socio(ana.id) is None and uow.cuentas.por_email("ana@ejemplo.es") is None
    assert uow.codigos_acceso.abiertos_de(ana.id) == ()
    assert uow.notificaciones.listar(id_socio=ana.id) == ()
    assert uow.suscripciones_push.de_socio(ana.id) == ()
    assert uow.fidelidad.de_socio(ana.id) == ()
    (valoracion,) = uow.actividades.valoraciones(con_rastros.id)
    assert (valoracion.estrellas, valoracion.comentario) == (4, None)
    with pytest.raises(ReglaIncumplida, match="ya está anonimizado"):
        priv.anonimizar(ana, HOY)
    with pytest.raises(ReglaIncumplida, match="anonimizado"):
        bib.modificar_socio(ana, nombre="Ana")
    if not isinstance(uow, UnidadDeTrabajoEnMemoria):
        otra = releer(bib)
        leida = otra.socios.obtener(ana.id)
        assert (leida.nombre, leida.apellidos, leida.documento, leida.tipo()) == (
            NOMBRE_ANONIMO,
            f"nº {ana.numero_carnet}",
            None,
            TipoSocio.ADULTO,
        )
        assert otra.actividades.valoraciones()[0].comentario is None
        otra.cerrar()


def test_no_se_anonimiza_con_prestamos_o_deuda(esc, priv):
    esc.bib.prestar(esc.ana, esc.qj1, HOY - timedelta(days=3))
    with pytest.raises(ReglaIncumplida, match="1 préstamos sin devolver"):
        priv.anonimizar(esc.ana, HOY)
    esc.bib.devolver(esc.qj1, HOY + timedelta(days=30))  # 9 días tarde: 4,50 €.
    with pytest.raises(ReglaIncumplida, match="debe dinero"):
        priv.anonimizar(esc.ana, HOY + timedelta(days=30))
    assert esc.ana.estado is EstadoSocio.ACTIVO and not esc.ana.anonimizado


# ===================== Exportar =====================
def test_exportar_reune_todo_sin_secretos(esc, priv, con_rastros):
    datos = priv.exportar(esc.ana, a_las(HOY))
    assert datos["exportado"] == "2026-12-07T10:00:00+01:00" and datos["biblioteca"] == "Biblioteca del barrio"
    assert datos["socio"]["nombre"] == "Ana" and datos["socio"]["email"] == "socio@ejemplo.es"
    assert datos["cuenta"] == {"email": "ana@ejemplo.es", "activa": True}
    assert [p["copia"] for p in datos["prestamos"]] == ["QJ-0001", "QJ-0002"]
    assert datos["prestamos"][1]["cargo"] == "8.50" and datos["pagos"][0]["importe"] == "8.50"
    assert datos["actividades"][0]["valoracion"] == {"estrellas": 4, "comentario": "Me encantó, gracias a Rosa"}
    assert [p["puntos"] for p in datos["puntos"]] == [10, 20, 5]
    assert datos["dispositivos"] == [{"nombre": "Móvil de Ana", "desde": "2026-12-04T10:00:00+01:00"}]
    assert len(datos["avisos"]) == 1 and datos["socio"]["tutor"] is None
    texto = repr(datos)
    for secreto in ("hash", "p256dh", "auth-ana", "clave-segura"):
        assert secreto not in texto


# ===================== Plazos diarios =====================
@pytest.fixture
def plazos(esc):
    """Socios y préstamos alrededor de cada fecha de corte (ver la cabecera)."""
    bib = esc.bib
    gente = {nombre: veterano(nombre) for nombre in ("Baja", "Reciente", "Deudor", "Lectora")}
    gente["Nino"] = veterano("Nino", nacimiento=date(2012, 6, 1), tutor=f.tutor())  # 7 años en 2020.
    for socio in gente.values():
        bib.registrar_socio(socio)
    bib.prestar(gente["Lectora"], esc.qj1, date(2023, 11, 20))
    bib.devolver(esc.qj1, date(2023, 12, 6))  # Antes del 07/12/2023: se desliga.
    bib.prestar(gente["Lectora"], esc.qj1, date(2023, 12, 6))  # No puede salir antes de volver.
    bib.devolver(esc.qj1, date(2023, 12, 7))  # Ese mismo día: se queda.
    bib.prestar(gente["Nino"], esc.qj2, date(2020, 1, 10))
    bib.devolver(esc.qj2, date(2020, 1, 20))
    bib.prestar(gente["Deudor"], esc.muy1, date(2025, 1, 1))
    bib.devolver(esc.muy1, date(2025, 3, 1))
    bib.dar_de_baja_socio(gente["Baja"], date(2025, 12, 7))
    bib.dar_de_baja_socio(gente["Reciente"], date(2025, 12, 8))
    bib.dar_de_baja_socio(gente["Deudor"], date(2025, 1, 2))
    cuentas = ServicioCuentas(bib._uow, f.CifradorFalso())
    cuentas.dar_codigo_acceso(esc.ana, ahora=a_las(date(2026, 11, 3), 23))  # Caducó el 06/11 a las 23:00: fuera.
    cuentas.dar_codigo_acceso(esc.luis, ahora=a_las(date(2026, 11, 4), 9))  # Caducó el 07/11 a las 9:00: se queda.
    return gente


def test_plazos_calculados_a_mano(esc, priv, plazos):
    uow = esc.bib._uow
    assert plazos["Deudor"].multas_pendientes > 0
    resultado = priv.aplicar_plazos(HOY)
    assert (
        resultado.bajas_por_caducidad,
        resultado.anonimizados,
        resultado.con_deuda,
        resultado.prestamos_desligados,
        resultado.codigos_borrados,
    ) == (0, 1, 1, 2, 1)
    assert plazos["Baja"].anonimizado and not plazos["Reciente"].anonimizado
    assert not plazos["Deudor"].anonimizado
    lectora = [p.fecha_devolucion for p in uow.prestamos.de_socio(plazos["Lectora"].id)]
    assert lectora == [date(2023, 12, 7)]
    adulto, infantil = (uow.privacidad.lector_anonimo(t) for t in (TipoSocio.ADULTO, TipoSocio.INFANTIL))
    assert uow.privacidad.lector_anonimo(TipoSocio.MAYOR) is None  # Solo se crea si hace falta.
    assert [p.fecha_devolucion for p in uow.prestamos.de_socio(adulto.id)] == [date(2023, 12, 6)]
    assert [p.fecha_salida for p in uow.prestamos.de_socio(infantil.id)] == [date(2020, 1, 10)]
    assert uow.prestamos.de_socio(plazos["Nino"].id) == ()
    # Los puntos de lo desligado se van; los del préstamo que se queda, no.
    assert [m.fecha for m in uow.fidelidad.de_socio(plazos["Lectora"].id)] == [date(2023, 12, 7)]
    assert uow.codigos_acceso.abiertos_de(esc.luis.id) != ()
    assert adulto not in esc.bib.socios and len(priv.estado(HOY).anonimizados_recientes) == 1
    assert priv.estado(HOY).pendientes == (plazos["Deudor"],)
    assert priv.aplicar_plazos(HOY) is None  # Una vez al día.
    otra_vez = priv.aplicar_plazos(HOY, forzar=True)
    assert (otra_vez.anonimizados, otra_vez.prestamos_desligados, otra_vez.codigos_borrados) == (0, 0, 0)
    assert priv.ajustes().ultima_ejecucion == HOY
    if not isinstance(uow, UnidadDeTrabajoEnMemoria):
        otra = releer(esc.bib)
        assert otra.privacidad.ajustes().ultima_ejecucion == HOY
        assert len(otra.prestamos.de_socio(plazos["Lectora"].id)) == 1
        assert otra.privacidad.lector_anonimo(TipoSocio.INFANTIL).id == infantil.id
        otra.cerrar()


def test_historial_sin_limite_no_desliga_nada(esc, priv, plazos):
    priv.cambiar_ajustes(meses_historial=None)
    assert priv.aplicar_plazos(HOY).prestamos_desligados == 0
    assert len(esc.bib._uow.prestamos.de_socio(plazos["Lectora"].id)) == 2


def test_historial_y_meses_de_uso_no_se_contradicen(esc, priv):
    esc.bib.cambiar_fidelidad(meses_uso=24)
    with pytest.raises(ReglaIncumplida, match="24 meses"):
        priv.cambiar_ajustes(meses_historial=18)
    priv.cambiar_ajustes(meses_historial=24)
    with pytest.raises(ReglaIncumplida, match="24 meses"):
        esc.bib.cambiar_fidelidad(meses_uso=36)


def test_baja_por_carnet_caducado_solo_con_aviso_previo(esc, priv):
    bib = esc.bib
    caducado = veterano("Caducado", caducidad_carnet=date(2024, 12, 7))
    manana = veterano("Manana", caducidad_carnet=date(2024, 12, 8))
    for socio in (caducado, manana):
        bib.registrar_socio(socio)
    priv.cambiar_ajustes(anios_carnet_caducado=2)
    assert [(s.nombre, d) for s, d in priv.socios_por_dar_de_baja(HOY)] == [
        ("Caducado", HOY),
        ("Manana", date(2026, 12, 8)),
    ]
    # Avisos en pausa: no se da de baja a nadie sin haberle avisado.
    assert priv.aplicar_plazos(HOY).bajas_por_caducidad == 0
    avisos = ServicioAvisos(
        bib._uow,
        {Canal.EMAIL: CanalEnMemoria(Canal.EMAIL)},
        nombre_biblioteca="Biblioteca del barrio",
        url_publica="https://b.es",
        plazos_privacidad=priv.aplicar_plazos,
        por_dar_de_baja=priv.socios_por_dar_de_baja,
    )
    avisos.cambiar_ajustes(activo=True, hoy=HOY - timedelta(days=29))
    assert priv.aplicar_plazos(HOY, forzar=True).bajas_por_caducidad == 0  # Activos hace 29 días: aún no.
    avisos.barrer(a_las(HOY, 9))
    claves = sorted(n.clave for n in bib._uow.notificaciones.listar())
    assert claves == [f"inactividad:{caducado.id}:2024-12-07:email", f"inactividad:{manana.id}:2024-12-08:email"]
    (n,) = [n for n in bib._uow.notificaciones.listar() if n.socio is manana]
    assert n.datos["fecha_baja"] == "08/12/2026" and n.datos["caducidad"] == "08/12/2024"
    avisos.cambiar_ajustes(activo=False)
    avisos.cambiar_ajustes(activo=True, hoy=HOY - timedelta(days=30))
    resultado = priv.aplicar_plazos(HOY, forzar=True)
    assert resultado.bajas_por_caducidad == 1 and caducado.baja_el == HOY and manana.baja_el is None


def test_los_avisos_de_un_menor_van_a_su_tutor(esc):
    leo = f.socio("Leo", nacimiento=date(2016, 3, 1), tutor=f.tutor(email="madre@ejemplo.es"))
    esc.bib.registrar_socio(leo)
    esc.bib.prestar(leo, esc.qj1, HOY)
    avisos = ServicioAvisos(
        esc.bib._uow,
        {Canal.EMAIL: CanalEnMemoria(Canal.EMAIL)},
        nombre_biblioteca="Biblioteca del barrio",
        url_publica="https://b.es",
    )
    avisos.cambiar_ajustes(activo=True, hoy=HOY)
    avisos.barrer(a_las(HOY + timedelta(days=19), 9))  # Vence el 28/12 (21 días): aviso 2 días antes.
    (n,) = esc.bib._uow.notificaciones.listar()
    assert (n.tipo, n.destino) == (TipoAviso.VENCE_PRONTO, "madre@ejemplo.es")

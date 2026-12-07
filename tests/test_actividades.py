"""Actividades: ficha, inscripciones con lista de espera, asistencia con puntos y valoraciones.

Escenario calculado a mano: hoy es el domingo 06/12/2026 a las 10:00 en Madrid. El club de
lectura es el viernes 11/12/2026 de 18:00 a 19:30, con 2 plazas; las inscripciones se cierran
2 horas antes (16:00). Asistir da 20 puntos y valorar 5.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

import fabricas as f
from biblioteca.aplicacion.actividades import Opinion, ServicioActividades, opinion_de
from biblioteca.dominio.actividades import Actividad, EstadoInscripcion, Inscripcion, Valoracion
from biblioteca.dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from biblioteca.dominio.fidelidad import MotivoPuntos, MovimientoPuntos
from biblioteca.dominio.utilidades import inicio_del_dia

MADRID = ZoneInfo("Europe/Madrid")
VIERNES = date(2026, 12, 11)


def a_las(dia: date, hora: int, minuto: int = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=MADRID)


AHORA = a_las(date(2026, 12, 6), 10)


def club(**extra) -> Actividad:
    datos = {"aforo": 2} | extra
    return Actividad(
        "Club de lectura: Nada",
        "Club de lectura",
        a_las(VIERNES, 18),
        a_las(VIERNES, 19, 30),
        "Sala polivalente",
        **datos,
    )


@pytest.fixture
def act(esc):
    return ServicioActividades(esc.bib._uow)


@pytest.fixture
def lleno(esc, act):
    """Club con Ana y Luis con plaza y Eva en lista de espera."""
    actividad = act.crear(**{campo: getattr(club(), campo) for campo in Actividad.CAMPOS_EDITABLES})
    for socio in (esc.ana, esc.luis, esc.eva):
        act.inscribir(actividad, socio, AHORA)
    return actividad


def apuntes_de(esc, socio):
    return [(m.fecha, m.motivo, m.puntos) for m in esc.bib.movimientos_de(socio)]


# ===================== Ficha =====================
def test_ficha_valida_y_calculos():
    a = club()
    assert (a.dia, a.cierre_inscripcion) == (VIERNES, a_las(VIERNES, 16))
    assert a.publico == "Todos los públicos" and a.edad_minima == 0 and a.puntos_asistencia == 20
    assert a.motivo_para_no_inscribir(a_las(VIERNES, 15, 59)) is None
    assert "cerradas" in a.motivo_para_no_inscribir(a_las(VIERNES, 16))
    assert "basta con venir" in club(con_inscripcion=False).motivo_para_no_inscribir(AHORA)


@pytest.mark.parametrize(
    ("cambio", "error"),
    [
        ({"fin": a_las(VIERNES, 18)}, ValueError),
        ({"aforo": 0}, ValueError),
        ({"aforo": True}, TypeError),
        ({"horas_cierre": 73}, ValueError),
        ({"puntos_asistencia": 101}, ValueError),
        ({"titulo": "  "}, ValueError),
        ({"inicio": datetime(2026, 12, 11, 18)}, ValueError),  # Sin zona horaria: ambiguo.
    ],
)
def test_ficha_rechaza_datos_invalidos(cambio, error):
    datos = {
        "titulo": "Club",
        "categoria": "Club",
        "inicio": a_las(VIERNES, 18),
        "fin": a_las(VIERNES, 19),
        "lugar": "Sala",
    } | cambio
    with pytest.raises(error):
        Actividad(**datos)


def test_editar_deshace_si_el_horario_queda_al_reves():
    a = club()
    with pytest.raises(ValueError, match="posterior"):
        a.editar(inicio=a_las(VIERNES, 20), lugar="Patio")
    assert (a.inicio, a.lugar) == (a_las(VIERNES, 18), "Sala polivalente")


def test_cancelar_exige_motivo_y_no_dos_veces():
    a = club()
    with pytest.raises(ValueError):
        a.cancelar(" ", AHORA)
    a.cancelar("Enfermedad de la ponente", AHORA)
    assert a.cancelada and a.motivo_cancelacion == "Enfermedad de la ponente"
    with pytest.raises(ReglaIncumplida, match="ya estaba cancelada"):
        a.cancelar("Otra vez", AHORA)
    assert "cancelada" in a.motivo_para_no_inscribir(AHORA)
    with pytest.raises(ReglaIncumplida, match="terminado"):
        club().cancelar("Tarde", a_las(VIERNES, 19, 30))


def test_inscripcion_cambios_de_estado():
    ana = f.socio()
    i = Inscripcion(club(), ana, AHORA, EstadoInscripcion.EN_ESPERA)
    assert i.plaza_desde is None and not i.con_plaza
    with pytest.raises(ReglaIncumplida):
        i.marcar_asistencia(True)
    i.dar_plaza(AHORA + timedelta(hours=1))
    assert i.con_plaza and i.desde_espera and i.plaza_desde == AHORA + timedelta(hours=1)
    i.marcar_asistencia(True)
    with pytest.raises(ReglaIncumplida, match="asistió"):
        i.dar_de_baja(AHORA)
    with pytest.raises(ValueError):
        Inscripcion(club(), ana, AHORA, EstadoInscripcion.BAJA)


def test_valoracion_y_movimientos_validan():
    ana = f.socio()
    i = Inscripcion(club(), ana, AHORA)
    with pytest.raises(ValueError):
        Valoracion(i, 6, None, VIERNES)
    assert Valoracion(i, 4, "   ", VIERNES).comentario is None
    with pytest.raises(ValueError, match="negativo"):
        MovimientoPuntos(ana, VIERNES, MotivoPuntos.ANULACION, 20, inscripcion=i)
    with pytest.raises(ValueError, match="negativo"):
        MovimientoPuntos(ana, VIERNES, MotivoPuntos.ASISTENCIA, -20, inscripcion=i)
    with pytest.raises(ValueError, match="otro socio"):
        MovimientoPuntos(f.socio("Luis"), VIERNES, MotivoPuntos.ASISTENCIA, 20, inscripcion=i)
    m = MovimientoPuntos(ana, VIERNES, MotivoPuntos.ANULACION, -20, inscripcion=i)
    assert str(m) == "11/12/2026 -20 Asistencia anulada: «Club de lectura: Nada»"


def test_inicio_del_dia_en_madrid():
    assert inicio_del_dia(date(2026, 12, 11)).isoformat() == "2026-12-10T23:00:00+00:00"  # Invierno: UTC+1.
    assert inicio_del_dia(date(2026, 7, 1)).isoformat() == "2026-06-30T22:00:00+00:00"  # Verano: UTC+2.


# ===================== Inscripciones =====================
def test_aforo_completo_pasa_a_lista_de_espera(esc, act, lleno):
    estados = [(i.socio, i.estado) for i in act.inscripciones(lleno)]
    assert estados == [
        (esc.ana, EstadoInscripcion.INSCRITO),
        (esc.luis, EstadoInscripcion.INSCRITO),
        (esc.eva, EstadoInscripcion.EN_ESPERA),
    ]
    plazas = act.plazas(lleno)
    assert (plazas.ocupadas, plazas.libres, plazas.en_espera, plazas.hay_sitio) == (2, 0, 1, False)
    with pytest.raises(Duplicado):
        act.inscribir(lleno, esc.ana, AHORA)


def test_al_darse_de_baja_la_plaza_pasa_al_primero_que_espera(esc, act, lleno):
    despues = AHORA + timedelta(hours=3)
    act.desapuntar(lleno, esc.ana, despues)
    eva = act.inscripcion(lleno, esc.eva)
    assert eva.con_plaza and eva.desde_espera and eva.plaza_desde == despues
    # Ana vuelve: entra al final, en espera (no recupera su sitio).
    ana = act.inscribir(lleno, esc.ana, despues + timedelta(minutes=5))
    assert ana.estado is EstadoInscripcion.EN_ESPERA and ana.baja_el is None
    with pytest.raises(NoEncontrado):
        act.desapuntar(lleno, f.socio("Pepe"), despues)
    with pytest.raises(NoEncontrado, match="no está registrado"):
        act.inscribir(lleno, f.socio("Pepe"), despues)


def test_no_se_desapunta_una_vez_empezada(esc, act, lleno):
    with pytest.raises(ReglaIncumplida, match="empezado"):
        act.desapuntar(lleno, esc.ana, a_las(VIERNES, 18))


def test_cierre_edad_y_baja(esc, act):
    infantil = act.crear(
        "Cuentacuentos", "Infantil", a_las(VIERNES, 17), a_las(VIERNES, 18), "Sala", edad_minima=18, horas_cierre=24
    )
    with pytest.raises(ReglaIncumplida, match="cerradas"):
        act.inscribir(infantil, esc.ana, a_las(date(2026, 12, 10), 17))
    nino = f.socio("Leo", nacimiento=date(2015, 1, 1))
    esc.bib.registrar_socio(nino)
    with pytest.raises(ReglaIncumplida, match="a partir de 18"):
        act.inscribir(infantil, nino, AHORA)
    esc.bib.dar_de_baja_socio(esc.luis)
    with pytest.raises(ReglaIncumplida, match="de baja"):
        act.inscribir(infantil, esc.luis, AHORA)
    assert act.inscribir(infantil, esc.ana, AHORA).con_plaza  # Sin aforo: siempre hay sitio.
    assert act.plazas(infantil).libres is None


def test_ampliar_aforo_da_plaza_a_la_espera_y_no_se_puede_bajar(esc, act, lleno):
    with pytest.raises(ReglaIncumplida, match="no puede bajar"):
        act.modificar(lleno, AHORA, aforo=1)
    with pytest.raises(ReglaIncumplida, match="apuntados"):
        act.modificar(lleno, AHORA, con_inscripcion=False)
    act.modificar(lleno, AHORA, aforo=3, lugar="Salón de actos")
    assert act.inscripcion(lleno, esc.eva).con_plaza and lleno.lugar == "Salón de actos"


def test_duplicar_copia_la_ficha_sin_inscritos(act, lleno):
    otra = act.duplicar(lleno, a_las(date(2026, 12, 18), 18), a_las(date(2026, 12, 18), 19, 30))
    assert otra.id != lleno.id and otra.titulo == lleno.titulo and otra.aforo == 2
    assert act.inscripciones(otra) == () and otra.dia == date(2026, 12, 18)


def test_proximas_y_pasadas(act, lleno):
    antigua = act.crear("Taller", "Taller", a_las(date(2026, 11, 20), 17), a_las(date(2026, 11, 20), 18), "Sala")
    hoy = act.crear("Hoy", "Taller", a_las(date(2026, 12, 6), 8), a_las(date(2026, 12, 6), 9), "Sala")
    proximas = act.proximas(AHORA)
    assert proximas.elementos == (hoy, lleno) and proximas.total == 2  # La de hoy sigue saliendo.
    assert act.pasadas(AHORA).elementos == (antigua,)
    assert act.categorias() == ("Club de lectura", "Taller")


# ===================== Asistencia y puntos =====================
def test_asistencia_suma_y_desmarcar_anula(esc, act, lleno):
    with pytest.raises(ReglaIncumplida, match="a partir del día"):
        act.marcar_asistencia(lleno, esc.ana, True, AHORA)
    en_la_sala = a_las(VIERNES, 18, 10)
    act.marcar_asistencia(lleno, esc.ana, True, en_la_sala)
    act.marcar_asistencia(lleno, esc.ana, True, en_la_sala)  # Repetir no suma dos veces.
    act.marcar_asistencia(lleno, esc.ana, False, en_la_sala)
    act.marcar_asistencia(lleno, esc.ana, False, en_la_sala)  # Ni anula dos veces.
    act.marcar_asistencia(lleno, esc.ana, True, en_la_sala)
    assert apuntes_de(esc, esc.ana) == [
        (VIERNES, MotivoPuntos.ASISTENCIA, 20),
        (VIERNES, MotivoPuntos.ANULACION, -20),
        (VIERNES, MotivoPuntos.ASISTENCIA, 20),
    ]
    assert esc.bib.puntuacion(esc.ana, VIERNES).puntos_uso == 20  # 20 - 20 + 20.


def test_quien_viene_sin_apuntarse_entra_si_hay_sitio(esc, act, lleno):
    en_la_sala = a_las(VIERNES, 18, 5)
    with pytest.raises(ReglaIncumplida, match="No queda sitio"):
        act.marcar_asistencia(lleno, esc.eva, True, en_la_sala)  # Eva espera, pero no hay plaza.
    with pytest.raises(NoEncontrado):
        act.marcar_asistencia(lleno, esc.eva, False, en_la_sala)
    act.desapuntar(lleno, esc.luis, a_las(VIERNES, 12))  # La plaza de Luis pasa a Eva.
    pepe = f.socio("Pepe")
    esc.bib.registrar_socio(pepe)
    with pytest.raises(ReglaIncumplida, match="No queda sitio"):
        act.marcar_asistencia(lleno, pepe, True, en_la_sala)
    act.modificar(lleno, a_las(VIERNES, 17), aforo=3)
    i = act.marcar_asistencia(lleno, pepe, True, en_la_sala)
    assert i.con_plaza and i.asistio and i.creada == en_la_sala
    assert apuntes_de(esc, pepe) == [(VIERNES, MotivoPuntos.ASISTENCIA, 20)]


def test_sin_puntos_de_asistencia_no_se_apunta_nada(esc, act):
    charla = act.crear("Charla", "Charla", a_las(VIERNES, 18), a_las(VIERNES, 19), "Sala", puntos_asistencia=0)
    act.inscribir(charla, esc.ana, AHORA)
    act.marcar_asistencia(charla, esc.ana, True, a_las(VIERNES, 18))
    act.marcar_asistencia(charla, esc.ana, False, a_las(VIERNES, 18))
    assert apuntes_de(esc, esc.ana) == []


def test_inasistencias_sin_sancion(esc, act, lleno):
    act.marcar_asistencia(lleno, esc.ana, True, a_las(VIERNES, 18))
    assert act.inasistencias(esc.luis, a_las(VIERNES, 19)) == ()  # Aún no ha terminado.
    (falta,) = act.inasistencias(esc.luis, a_las(VIERNES, 19, 30))
    assert falta.actividad is lleno
    assert act.inasistencias(esc.ana, a_las(VIERNES, 20)) == ()
    assert act.inasistencias(esc.eva, a_las(VIERNES, 20)) == ()  # Estaba en espera: no tenía plaza.


def test_cancelada_no_admite_inscripciones_ni_asistencia(esc, act, lleno):
    act.cancelar(lleno, "Enfermedad de la ponente", AHORA)
    with pytest.raises(ReglaIncumplida, match="cancelada"):
        act.inscribir(lleno, esc.eva, AHORA)
    with pytest.raises(ReglaIncumplida, match="cancelada"):
        act.marcar_asistencia(lleno, esc.ana, True, a_las(VIERNES, 18))
    with pytest.raises(ReglaIncumplida, match="cancelada"):
        act.modificar(lleno, AHORA, lugar="Patio")
    assert act.inasistencias(esc.ana, a_las(VIERNES, 20)) == ()


# ===================== Valoraciones =====================
def test_solo_valora_quien_asistio_una_vez_y_en_plazo(esc, act, lleno):
    act.marcar_asistencia(lleno, esc.ana, True, a_las(VIERNES, 18))
    with pytest.raises(ReglaIncumplida, match="aún no ha terminado"):
        act.valorar(lleno, esc.ana, 5, None, a_las(VIERNES, 19))
    with pytest.raises(ReglaIncumplida, match="asistieron"):
        act.valorar(lleno, esc.luis, 5, None, a_las(VIERNES, 20))
    with pytest.raises(NoEncontrado):
        act.valorar(lleno, f.socio("Pepe"), 5, None, a_las(VIERNES, 20))
    assert act.ultimo_dia_para_valorar(lleno) == date(2027, 1, 10)  # 11/12 + 30 días.
    with pytest.raises(ReglaIncumplida, match="10/01/2027"):
        act.valorar(lleno, esc.ana, 5, None, a_las(date(2027, 1, 11), 9))
    sabado = a_las(date(2026, 12, 12), 11)
    v = act.valorar(lleno, esc.ana, 4, "Muy buena tertulia", sabado)
    assert (v.estrellas, v.comentario, v.fecha) == (4, "Muy buena tertulia", date(2026, 12, 12))
    with pytest.raises(ReglaIncumplida, match="Ya has valorado"):
        act.valorar(lleno, esc.ana, 5, None, sabado)
    assert apuntes_de(esc, esc.ana) == [
        (VIERNES, MotivoPuntos.ASISTENCIA, 20),
        (date(2026, 12, 12), MotivoPuntos.VALORACION, 5),
    ]
    assert act.valoraciones(lleno) == (v,)


def test_puntos_por_valorar_configurables(esc, act, lleno):
    esc.bib.cambiar_fidelidad(puntos_valoracion=0)
    act.marcar_asistencia(lleno, esc.ana, True, a_las(VIERNES, 18))
    act.valorar(lleno, esc.ana, 3, None, a_las(VIERNES, 20))
    assert apuntes_de(esc, esc.ana) == [(VIERNES, MotivoPuntos.ASISTENCIA, 20)]


def test_media_a_mano_y_publica_desde_tres():
    i = Inscripcion(club(), f.socio(), AHORA)
    assert opinion_de([]) == Opinion(0, None)
    dos = opinion_de([Valoracion(i, 5, None, VIERNES), Valoracion(i, 4, None, VIERNES)])
    assert (dos.media, dos.publica) == (Decimal("4.5"), False)
    tres = opinion_de([Valoracion(i, e, None, VIERNES) for e in (5, 4, 4)])
    assert (tres.media, tres.publica) == (Decimal("4.3"), True)  # 13 / 3 = 4,33 -> 4,3.
    redondeo = opinion_de([Valoracion(i, e, None, VIERNES) for e in (5, 5, 4, 4)])
    assert redondeo.media == Decimal("4.5")


def test_resumen_por_categoria(esc, act, lleno):
    taller = act.crear("Taller", "Taller", a_las(VIERNES, 10), a_las(VIERNES, 11), "Sala")
    act.cancelar(
        act.crear("Otro club", "Club de lectura", a_las(VIERNES, 9), a_las(VIERNES, 10), "Sala"), "Sin ponente", AHORA
    )
    for socio in (esc.ana, esc.luis):
        act.marcar_asistencia(lleno, socio, True, a_las(VIERNES, 18))
    act.valorar(lleno, esc.ana, 5, None, a_las(VIERNES, 20))
    act.valorar(lleno, esc.luis, 4, None, a_las(VIERNES, 20))
    club_lectura, talleres = act.resumen_por_categoria(a_las(VIERNES, 20))
    assert (
        club_lectura.categoria,
        club_lectura.actividades,
        club_lectura.inscritos,
        club_lectura.asistentes,
        club_lectura.opinion,
    ) == ("Club de lectura", 1, 2, 2, Opinion(2, Decimal("4.5")))
    assert (talleres.categoria, talleres.actividades, talleres.inscritos) == ("Taller", 1, 0)
    assert taller.id is not None

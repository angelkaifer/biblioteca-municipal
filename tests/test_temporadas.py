"""Temporadas: ruta de retos, premios por el camino, sello y puntos (calculado a mano).

Escenario: «Ruta lectora de invierno 2027», del 01/01/2027 al 31/03/2027, premios de fábrica
(1 sello «Primer paso», 2 cartón, 3 +20 puntos, 4 marcapáginas, 5 +30 puntos) y 50 puntos al
completar. Ruta general (12 años o más) con los 6 retos del ejemplo; ruta infantil con 3.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

import fabricas as f
from biblioteca.aplicacion.actividades import ServicioActividades
from biblioteca.aplicacion.temporadas import ServicioTemporadas, hechos_de, revisar_ruta
from biblioteca.dominio.actividades import Actividad
from biblioteca.dominio.errores import NoEncontrado, ReglaIncumplida
from biblioteca.dominio.fidelidad import AjustesFidelidad, MotivoPuntos, MovimientoPuntos
from biblioteca.dominio.prestamos import Prestamo
from biblioteca.dominio.temporadas import (
    PREMIOS_DE_FABRICA,
    Hechos,
    PremioRuta,
    Reto,
    Ruta,
    Sello,
    Temporada,
    TipoReto,
    avance,
    calcular_progreso,
)

MADRID = ZoneInfo("Europe/Madrid")
INICIO, FIN = date(2027, 1, 1), date(2027, 3, 31)

RETOS = (
    Reto("Descubre un tema nuevo", TipoReto.MATERIA_NUEVA),
    Reto("Prueba otro formato", TipoReto.TIPO_OBRA, parametro="Revista"),
    Reto("Ven a una actividad", TipoReto.ASISTENCIAS),
    Reto("Cuéntanos qué te pareció", TipoReto.VALORACIONES),
    Reto("Un clásico", TipoReto.OBRA_ANTERIOR, parametro="1950"),
    Reto("Todo a tiempo", TipoReto.DEVOLUCIONES_A_TIEMPO, 3),
)
GENERAL = Ruta("Ruta general", RETOS, edad_minima=12)
INFANTIL = Ruta("Ruta infantil", RETOS[2:5], edad_maxima=11)


def invierno(**extra) -> Temporada:
    return Temporada("Ruta lectora de invierno 2027", INICIO, FIN, [INFANTIL, GENERAL], **extra)


def a_las(dia: date, hora: int) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, tzinfo=MADRID)


@pytest.fixture
def tem(esc):
    return ServicioTemporadas(esc.bib._uow)


@pytest.fixture
def ruta(esc, tem):
    """Temporada guardada, la revista con tema propio y dos socios antiguos con el carnet al día."""
    esc.muy.editar(materias=["Ciencia"])
    sofia = f.socio("Sofía", "Vidal Ros", fecha_alta=date(2020, 1, 1), caducidad_carnet=date(2030, 1, 1))
    nico = f.socio("Nico", "Vidal Ros", date(2018, 6, 1), fecha_alta=date(2024, 1, 1),
                   caducidad_carnet=date(2030, 1, 1))
    esc.bib.registrar_socio(sofia)
    esc.bib.registrar_socio(nico)
    return tem.crear(**{c: getattr(invierno(), c) for c in Temporada.CAMPOS_EDITABLES}), sofia, nico


def ruta_de(esc, socio):
    return [(m.fecha, m.casilla, m.puntos) for m in esc.bib.movimientos_de(socio) if m.motivo is MotivoPuntos.RUTA]


# ===================== Dominio =====================
@pytest.mark.parametrize(("tipo", "parametro", "error"), [
    (TipoReto.MATERIA_NUEVA, "x", ValueError),  # No lleva parámetro.
    (TipoReto.TIPO_OBRA, None, TypeError),
    (TipoReto.TIPO_OBRA, "cómic", ValueError),
    (TipoReto.SECCION, "N-1", ValueError),
    (TipoReto.SECCION, "ABCDEF", ValueError),
    (TipoReto.OBRA_ANTERIOR, "mil", ValueError),
    (TipoReto.OBRA_ANTERIOR, "1200", ValueError),
])
def test_reto_rechaza_parametros_que_no_encajan(tipo, parametro, error):
    with pytest.raises(error):
        Reto("Reto", tipo, parametro=parametro)


def test_reto_normaliza_parametros_y_valida_cantidad():
    assert Reto("Formato", TipoReto.TIPO_OBRA, parametro=" Revista ").parametro == "revista"
    assert Reto("Sección", TipoReto.SECCION, parametro="dvd").parametro == "DVD"
    with pytest.raises(ValueError):
        Reto("Muchas", TipoReto.ASISTENCIAS, 51)
    with pytest.raises(TypeError):
        Reto("Bool", TipoReto.ASISTENCIAS, True)


def test_ruta_y_temporada_validan():
    with pytest.raises(ValueError):
        Ruta("Vacía", ())
    with pytest.raises(ValueError):
        Ruta("Edades al revés", RETOS, edad_minima=12, edad_maxima=8)
    with pytest.raises(ValueError):
        Temporada("Al revés", FIN, INICIO, [GENERAL])
    with pytest.raises(ValueError):
        Temporada("Repetidas", INICIO, FIN, [GENERAL, Ruta("ruta GENERAL", RETOS)])
    with pytest.raises(ValueError):
        Temporada("Premios repetidos", INICIO, FIN, [GENERAL], premios=[PremioRuta(2, "a"), PremioRuta(2, "b")])
    with pytest.raises(ValueError):
        Temporada("Muchos puntos", INICIO, FIN, [GENERAL], puntos_final=201)
    t = invierno(premios=[PremioRuta(3, "Tres", 20), PremioRuta(1, "Uno")])
    assert [p.retos for p in t.premios] == [1, 3]  # Ordenados.
    with pytest.raises(ValueError):
        t.editar(fin=date(2026, 12, 31))
    assert t.fin == FIN  # Deshecho.


def test_ruta_por_edad_al_empezar_y_premios_de_cada_ruta():
    t = invierno()
    nina = f.socio("Lía", nacimiento=date(2015, 1, 2))  # 11 años el 01/01/2027: infantil.
    cumple = f.socio("Leo", nacimiento=date(2015, 1, 1))  # Cumple 12 ese día: general.
    assert t.ruta_de(nina) is INFANTIL and t.ruta_de(cumple) is GENERAL
    assert [p.retos for p in t.premios_de(GENERAL)] == [1, 2, 3, 4, 5]
    assert [p.retos for p in t.premios_de(INFANTIL)] == [1, 2]  # La 3 es completarla.
    solo_adultos = Temporada("Adultos", INICIO, FIN, [Ruta("Adultos", RETOS, edad_minima=18)])
    assert solo_adultos.ruta_de(nina) is None


def test_avance_de_cada_tipo_calculado_a_mano(esc):
    esc.muy.editar(materias=["Ciencia"])
    ana = esc.ana
    quijote = Prestamo(esc.qj1, ana, date(2027, 1, 4))
    revista = Prestamo(esc.muy1, ana, date(2027, 1, 4))
    tarde = Prestamo(esc.qj2, ana, date(2027, 1, 5))
    quijote.cerrar(date(2027, 1, 10))
    tarde.cerrar(date(2027, 3, 1))  # Vencía antes: con retraso.
    hechos = Hechos((quijote, revista), (quijote,), frozenset({"novela"}), asistencias=2, valoraciones=1)
    assert avance(RETOS[0], hechos) == 2  # Clásicos y Ciencia: "novela" ya se la llevó el año anterior.
    assert avance(RETOS[1], hechos) == 1
    assert avance(Reto("Sección", TipoReto.SECCION, parametro="N"), hechos) == 2  # Las dos copias están en N.
    assert avance(Reto("Sección", TipoReto.SECCION, parametro="DVD"), hechos) == 0
    assert avance(RETOS[4], hechos) == 1  # 1605 < 1950; la revista es de 2026.
    assert (avance(RETOS[2], hechos), avance(RETOS[3], hechos)) == (2, 1)
    assert avance(RETOS[5], hechos) == 1
    assert avance(RETOS[5], Hechos(devoluciones=(quijote, tarde))) == 0  # Una con retraso: a cero.
    progreso = calcular_progreso(invierno(), GENERAL, hechos)
    assert [e.hecho for e in progreso.retos] == [1, 1, 1, 1, 1, 1]  # Sin pasar de la cantidad.
    assert (progreso.cumplidos, progreso.completada, [p.retos for p in progreso.alcanzados]) == (5, False,
                                                                                                [1, 2, 3, 4, 5])


def test_sello_dentro_de_la_temporada_y_apunte_de_ruta():
    t, ana = invierno(), f.socio()
    assert str(Sello(ana, t, FIN)) == "Sello de Ruta lectora de invierno 2027 (31/03/2027)"
    with pytest.raises(ReglaIncumplida):
        Sello(ana, t, date(2027, 4, 1))
    with pytest.raises(ValueError):
        MovimientoPuntos(ana, INICIO, MotivoPuntos.RUTA, 20)  # Sin temporada ni casilla.
    with pytest.raises(ValueError):
        MovimientoPuntos(ana, INICIO, MotivoPuntos.DEVOLUCION, 10, temporada=t, casilla=3)
    m = MovimientoPuntos(ana, INICIO, MotivoPuntos.RUTA, 20, temporada=t, casilla=3)
    assert m.detalle == "Ruta lectora de invierno 2027: 3 retos cumplidos"


def test_los_puntos_de_la_ruta_no_cuentan_para_el_tope_semanal():
    t, ana = invierno(), f.socio(fecha_alta=date(2027, 1, 1))
    lunes = date(2027, 1, 4)
    movimientos = [MovimientoPuntos(ana, lunes, MotivoPuntos.DEVOLUCION, 10) for _ in range(11)]
    movimientos += [MovimientoPuntos(ana, lunes, MotivoPuntos.RUTA, p, temporada=t, casilla=c)
                    for c, p in ((3, 20), (5, 30), (6, 50))]
    # 110 de devoluciones en una semana: cuentan 100; más 100 de la ruta = 200 de uso. 0 años.
    assert AjustesFidelidad().puntuacion(ana, movimientos, lunes).puntos_uso == 200


# ===================== Servicio =====================
def test_ruta_completa_calculada_a_mano(esc, tem, ruta):
    temporada, sofia, _ = ruta
    bib = esc.bib
    bib.prestar(sofia, esc.qj1, date(2026, 12, 10))  # Antes de la temporada: Novela y Clásicos ya no son nuevos.
    bib.devolver(esc.qj1, date(2026, 12, 20))
    assert ruta_de(esc, sofia) == []

    bib.prestar(sofia, esc.qj1, date(2027, 1, 4))  # Un clásico: 1 reto.
    assert ruta_de(esc, sofia) == [] and tem.progreso(sofia, date(2027, 1, 4)).cumplidos == 1
    bib.prestar(sofia, esc.muy1, date(2027, 1, 4))  # Revista con tema nuevo: 3 retos -> +20.
    assert ruta_de(esc, sofia) == [(date(2027, 1, 4), 3, 20)]
    bib.devolver(esc.qj1, date(2027, 1, 10))
    bib.devolver(esc.muy1, date(2027, 1, 10))
    bib.prestar(sofia, esc.alien1, date(2027, 1, 11))
    bib.devolver(esc.alien1, date(2027, 1, 13))  # Películas, 3 días. 3 a tiempo: 4 retos (marcapáginas, sin puntos).
    progreso = tem.progreso(sofia, date(2027, 1, 13))
    assert (progreso.cumplidos, [p.retos for p in progreso.alcanzados]) == (4, [1, 2, 3, 4])

    act = ServicioActividades(bib._uow)
    dia = date(2027, 1, 20)
    club = act.crear("Club de lectura", "Club", a_las(dia, 18), a_las(dia, 19), "Sala")
    act.inscribir(club, sofia, a_las(date(2027, 1, 15), 10))
    act.marcar_asistencia(club, sofia, True, a_las(dia, 19))  # 5 retos -> +30.
    act.valorar(club, sofia, 5, ahora=a_las(date(2027, 1, 21), 9))  # 6: completa -> sello y +50.

    assert ruta_de(esc, sofia) == [(date(2027, 1, 4), 3, 20), (date(2027, 1, 20), 5, 30), (date(2027, 1, 21), 6, 50)]
    (sello,) = tem.sellos_de(sofia)
    assert (sello.temporada, sello.fecha) == (temporada, date(2027, 1, 21))
    assert tem.sello_de(sofia, temporada) is sello
    with bib._uow:
        assert revisar_ruta(bib._uow, sofia, date(2027, 1, 22)).completada  # Idempotente: nada nuevo.
    assert len(ruta_de(esc, sofia)) == 3 and len(tem.sellos_de(sofia)) == 1
    # Lo ganado se queda aunque un reto deje de cumplirse: una devolución tardía pone a cero "Todo a tiempo".
    bib.prestar(sofia, esc.qj2, date(2027, 2, 1))
    bib.devolver(esc.qj2, date(2027, 3, 30))
    assert tem.progreso(sofia, date(2027, 3, 30)).cumplidos == 5 and len(ruta_de(esc, sofia)) == 3


def test_ruta_infantil_y_hechos_fuera_de_fechas(esc, tem, ruta):
    temporada, _, nico = ruta  # 8 años el 01/01/2027: ruta infantil (3 retos; premios 1 y 2 sin puntos).
    assert temporada.ruta_de(nico) is INFANTIL
    esc.bib.prestar(nico, esc.qj1, date(2026, 12, 30))  # Sale antes de la temporada: no cuenta.
    esc.bib.devolver(esc.qj1, date(2027, 1, 2))  # La devolución sí, pero en su ruta no hay ese reto.
    hechos = hechos_de(esc.bib._uow, nico, temporada)
    assert (len(hechos.prestamos), len(hechos.devoluciones)) == (0, 1)
    assert hechos.materias_previas == frozenset({"Novela", "Clásicos"})
    assert tem.progreso(nico, date(2027, 1, 2)).cumplidos == 0
    assert tem.progreso(nico, date(2027, 4, 1)) is None  # Sin temporada ese día.


def test_crear_y_modificar_temporadas(esc, tem, ruta):
    temporada, *_ = ruta
    with pytest.raises(ReglaIncumplida, match="Coincide"):
        tem.crear("Otra", date(2027, 3, 31), date(2027, 6, 30), [GENERAL])
    primavera = tem.crear("Primavera 2027", date(2027, 4, 1), date(2027, 6, 30), [GENERAL])
    assert tem.todas() == (primavera, temporada)
    assert tem.en_curso(date(2027, 4, 1)) is primavera and tem.obtener(temporada.id) is temporada
    tem.modificar(temporada, date(2026, 12, 6), puntos_final=60, rutas=[GENERAL])  # Aún no ha empezado.
    assert (temporada.puntos_final, temporada.rutas) == (60, (GENERAL,))
    with pytest.raises(ReglaIncumplida, match="ya ha empezado"):
        tem.modificar(temporada, date(2027, 1, 2), puntos_final=70)
    with pytest.raises(ReglaIncumplida, match="Coincide"):
        tem.modificar(temporada, date(2027, 1, 2), fin=date(2027, 4, 15))
    with pytest.raises(ReglaIncumplida, match="antes de hoy"):
        tem.modificar(temporada, date(2027, 2, 1), fin=date(2027, 1, 31))
    tem.modificar(temporada, date(2027, 1, 2), nombre="Invierno 2027", fin=date(2027, 3, 30))
    assert (temporada.nombre, temporada.fin) == ("Invierno 2027", date(2027, 3, 30))
    with pytest.raises(NoEncontrado):
        tem.obtener(999)
    with pytest.raises(NoEncontrado):
        tem.modificar(invierno(), nombre="Suelta")
    with pytest.raises(NoEncontrado):
        tem.progreso(f.socio("Sin", "Alta"))


def test_premios_de_fabrica():
    assert [(p.retos, p.puntos) for p in PREMIOS_DE_FABRICA] == [(1, 0), (2, 0), (3, 20), (4, 0), (5, 30)]


def test_temporada_releida_de_la_base_de_datos(esc, tem, ruta):
    if f.ALMACEN == "memoria":
        pytest.skip("Solo tiene sentido releer en un almacén SQL")
    temporada, sofia, _ = ruta
    tem.modificar(temporada, date(2026, 12, 6), premios=[PremioRuta(1, "Chapa", 5)], rutas=[GENERAL, INFANTIL])
    with esc.bib._uow:
        esc.bib._uow.temporadas.agregar_sello(Sello(sofia, temporada, date(2027, 2, 1)))
        esc.bib._uow.fidelidad.agregar(MovimientoPuntos(sofia, date(2027, 2, 1), MotivoPuntos.RUTA, 5,
                                                        temporada=temporada, casilla=1))
    otra = f.UnidadDeTrabajoSql(esc.bib._uow._motor)
    try:
        leida = otra.temporadas.obtener(temporada.id)
        assert (leida.nombre, leida.inicio, leida.fin, leida.puntos_final) == (temporada.nombre, INICIO, FIN, 50)
        assert leida.rutas == (GENERAL, INFANTIL) and leida.premios == (PremioRuta(1, "Chapa", 5),)
        (sello,) = otra.temporadas.sellos_de(sofia.id)
        assert sello.temporada is leida and sello.fecha == date(2027, 2, 1)
        (apunte,) = otra.fidelidad.de_socio(sofia.id)
        assert (apunte.temporada, apunte.casilla) == (leida, 1)
        assert otra.temporadas.en_curso(date(2027, 3, 31)) is leida and otra.temporadas.en_curso(FIN.replace(day=30))
        with pytest.raises(ValueError):
            otra.temporadas.agregar_sello(Sello(otra.socios.obtener(sofia.id), leida, date(2027, 2, 2)))
    finally:
        otra.cerrar()


def test_un_sello_por_socio_y_temporada(esc, ruta):
    temporada, sofia, _ = ruta
    with esc.bib._uow:
        esc.bib._uow.temporadas.agregar_sello(Sello(sofia, temporada, INICIO))
    with pytest.raises(ValueError):
        esc.bib._uow.temporadas.agregar_sello(Sello(sofia, temporada, FIN))


def test_actividad_sin_temporada_no_falla(esc):
    act = ServicioActividades(esc.bib._uow)
    dia = date(2026, 12, 11)
    club = act.crear("Club", "Club", a_las(dia, 18), a_las(dia, 19), "Sala")
    act.marcar_asistencia(club, esc.ana, True, a_las(dia, 19))
    assert esc.bib._uow.temporadas.en_curso(dia) is None
    assert isinstance(club, Actividad)


@pytest.mark.parametrize(("reto", "frase"), [
    (RETOS[0], "Llévate 1 obra de un tema que no te llevaste el año anterior"),
    (Reto("Cine", TipoReto.TIPO_OBRA, 2, "audiovisual"), "Llévate 2 películas o audiovisuales"),
    (Reto("Sección", TipoReto.SECCION, parametro="N"), "Llévate 1 obra de la sección N"),
    (RETOS[2], "Ven a 1 actividad de la biblioteca"),
    (Reto("Valora", TipoReto.VALORACIONES, 2), "Valora 2 actividades a las que hayas venido"),
    (RETOS[4], "Llévate 1 obra publicada antes de 1950"),
    (RETOS[5], "Devuelve 3 préstamos a tiempo, sin ningún retraso en la temporada"),
])
def test_explicacion_de_cada_reto(reto, frase):
    assert reto.explicacion() == frase
    assert Reto("Sección", TipoReto.SECCION, parametro="N").explicacion("Narrativa").endswith("sección Narrativa")

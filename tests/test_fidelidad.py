"""Plan de fidelidad: puntuación (antigüedad + uso), niveles, beneficios y puntos al operar."""

from datetime import date
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca.dominio.ejemplares import EstadoFisico
from biblioteca.dominio.fidelidad import (
    NIVELES_DE_FABRICA,
    AjustesFidelidad,
    Beneficios,
    MotivoPuntos,
    MovimientoPuntos,
    NivelFidelidad,
)
from biblioteca.dominio.prestamos import Prestamo
from biblioteca.dominio.utilidades import anios_cumplidos, sumar_anios, sumar_meses

HOY = date(2026, 12, 6)  # Domingo: la semana va del lunes 30/11 al domingo 06/12.


def socio_antiguo(nombre: str, alta: date):
    """Socio dado de alta hace años, con el carnet al día (si no, no tendría beneficios)."""
    return f.socio(nombre, fecha_alta=alta, caducidad_carnet=date(2030, 1, 1))


def apuntes(socio, *fechas_y_puntos):
    return [MovimientoPuntos(socio, fecha, MotivoPuntos.DEVOLUCION, puntos) for fecha, puntos in fechas_y_puntos]


# ===================== Fechas =====================
@pytest.mark.parametrize(
    ("fecha", "meses", "esperada"),
    [
        (date(2026, 12, 6), -12, date(2025, 12, 6)),
        (date(2026, 3, 31), -1, date(2026, 2, 28)),  # El 31/02 no existe: último día del mes.
        (date(2024, 2, 29), 12, date(2025, 2, 28)),
        (date(2026, 1, 15), -13, date(2024, 12, 15)),
    ],
)
def test_sumar_meses(fecha, meses, esperada):
    assert sumar_meses(fecha, meses) == esperada


def test_anios_cumplidos_y_sumar_anios():
    assert anios_cumplidos(date(2019, 3, 15), date(2026, 3, 14)) == 6
    assert anios_cumplidos(date(2019, 3, 15), date(2026, 3, 15)) == 7
    assert anios_cumplidos(date(2027, 1, 1), HOY) == -1
    assert sumar_anios(date(2024, 2, 29), 1) == date(2025, 2, 28)


# ===================== Puntuación =====================
def test_puntuacion_calculada_a_mano():
    ajustes = AjustesFidelidad()
    ana = socio_antiguo("Ana", date(2019, 3, 15))
    movimientos = apuntes(
        ana,
        (date(2025, 12, 6), 10),  # Fuera: el periodo empieza el 07/12/2025.
        (date(2025, 12, 7), 5),  # Dentro, primer día.
        *[(date(2026, 12, d), 10) for d in (1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6)],  # 120 en una semana: cuentan 100.
    )
    p = ajustes.puntuacion(ana, movimientos, HOY)
    # 7 años x 25 = 175; uso 5 + 100 = 105; total 280: Lector habitual (150), faltan 120 para Gran lector (400).
    assert (p.anios, p.puntos_antiguedad, p.puntos_uso, p.total) == (7, 175, 105, 280)
    assert p.uso_desde == date(2025, 12, 7)
    assert (p.nivel.nombre, p.siguiente.nombre, p.faltan) == ("Lector habitual", "Gran lector", 120)
    assert p.sellos == (5,)


def test_la_antiguedad_sola_sube_de_nivel_y_tiene_tope():
    pedro = socio_antiguo("Pedro", date(1990, 1, 10))
    p = AjustesFidelidad().puntuacion(pedro, [], HOY)
    # 36 años, pero cuentan 20: 20 x 25 = 500 -> Gran lector sin haber usado la biblioteca este año.
    assert (p.anios, p.puntos_antiguedad, p.puntos_uso, p.nivel.nombre, p.faltan) == (36, 500, 0, "Gran lector", 200)
    assert p.sellos == (5, 10, 15, 20, 25, 30, 35)


def test_un_socio_nuevo_empieza_en_el_primer_nivel():
    eva = f.socio("Eva", fecha_alta=HOY)
    p = AjustesFidelidad().puntuacion(eva, [], HOY)
    assert (p.total, p.nivel.nombre, p.siguiente.nombre, p.faltan, p.sellos) == (
        0,
        "Lector",
        "Lector habitual",
        150,
        (),
    )


def test_umbrales_de_nivel():
    ajustes = AjustesFidelidad()
    assert [ajustes.nivel_de(n).nombre for n in (0, 149, 150, 399, 400, 699, 700, 5000)] == [
        "Lector",
        "Lector",
        "Lector habitual",
        "Lector habitual",
        "Gran lector",
        "Gran lector",
        "Lector de honor",
        "Lector de honor",
    ]
    assert ajustes.siguiente(ajustes.niveles[-1]) is None


def test_los_ajustes_cambian_el_calculo():
    ajustes = AjustesFidelidad(puntos_por_anio=10, tope_semanal=15, meses_uso=1)
    ana = socio_antiguo("Ana", date(2016, 12, 6))
    p = ajustes.puntuacion(
        ana, apuntes(ana, (date(2026, 11, 6), 10), (date(2026, 11, 7), 10), (HOY, 10), (HOY, 10)), HOY
    )
    # 10 años x 10 = 100; con 1 mes cuenta desde el 07/11: 10 (semana del 02/11) + min(20, 15) = 25.
    assert (p.puntos_antiguedad, p.puntos_uso, p.uso_desde) == (100, 25, date(2026, 11, 7))


# ===================== Reglas del plan =====================
@pytest.mark.parametrize(
    ("niveles", "mensaje"),
    [
        ([], "entre 1 y 10"),
        ([NivelFidelidad("Lector", 10)], "empezar en 0"),
        ([NivelFidelidad("A", 0), NivelFidelidad("B", 0)], "misma puntuación"),
        ([NivelFidelidad("Lector", 0), NivelFidelidad("lector", 100)], "llamarse igual"),
        ([NivelFidelidad("A", 0, Beneficios(1)), NivelFidelidad("B", 100)], "«B» no puede dar menos que «A»"),
        ([NivelFidelidad(str(n), n) for n in range(11)], "entre 1 y 10"),
    ],
)
def test_niveles_no_validos(niveles, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        AjustesFidelidad(niveles=niveles)


def test_los_niveles_se_ordenan_y_editar_es_atomico():
    ajustes = AjustesFidelidad(niveles=[NivelFidelidad("Plata", 100, Beneficios(1)), NivelFidelidad("Bronce", 0)])
    assert [n.nombre for n in ajustes.niveles] == ["Bronce", "Plata"]
    with pytest.raises(ValueError):
        ajustes.editar(puntos_por_anio=50, tope_semanal=0)
    assert (ajustes.puntos_por_anio, ajustes.tope_semanal) == (25, 100)
    with pytest.raises(ValueError, match="No se puede cambiar"):
        ajustes.editar(nivel="x")


@pytest.mark.parametrize(
    ("datos", "error"),
    [
        ((6, 0, 0), ValueError),
        ((0, 5, 0), ValueError),
        ((0, 0, 8), ValueError),
        ((-1, 0, 0), ValueError),
        ((True, 0, 0), TypeError),
    ],
)
def test_beneficios_fuera_de_rango(datos, error):
    with pytest.raises(error):
        Beneficios(*datos)


def test_beneficios_en_frases():
    assert Beneficios(1, 2, 4).textos() == (
        "1 préstamo más a la vez",
        "2 renovaciones más por préstamo",
        "4 días más para recoger una reserva",
    )
    assert Beneficios().textos() == () and not Beneficios()


def test_nivel_no_valido():
    with pytest.raises(ValueError):
        NivelFidelidad(" ", 0)
    with pytest.raises(ValueError):
        NivelFidelidad("x" * 41, 0)
    with pytest.raises(TypeError):
        NivelFidelidad("Lector", 0, beneficios=(1, 0, 0))


def test_apunte_no_valido(esc):
    with pytest.raises(ValueError):
        MovimientoPuntos(esc.ana, HOY, MotivoPuntos.DEVOLUCION, 0)
    prestamo = Prestamo(esc.qj1, esc.luis, HOY)
    with pytest.raises(ValueError, match="otro socio"):
        MovimientoPuntos(esc.ana, HOY, MotivoPuntos.DEVOLUCION, 10, prestamo)


# ===================== Puntos al operar =====================
def test_devolver_a_tiempo_da_puntos_y_tarde_o_danado_no(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))  # Límite 31/01.
    esc.bib.devolver(esc.qj1, date(2026, 1, 31))  # El último día cuenta como a tiempo.
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 2, 1))
    esc.bib.devolver(esc.qj1, date(2026, 2, 23))  # 1 día tarde.
    esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 10))
    esc.bib.devolver(esc.qj2, date(2026, 1, 12), EstadoFisico.DANADO)  # A tiempo, pero con cargo.
    (apunte,) = esc.bib.movimientos_de(esc.ana)
    assert (apunte.fecha, apunte.motivo, apunte.puntos) == (date(2026, 1, 31), MotivoPuntos.DEVOLUCION, 10)
    assert apunte.detalle == "Devolución a tiempo: «Don Quijote de la Mancha»"
    assert str(apunte) == "31/01/2026 +10 Devolución a tiempo: «Don Quijote de la Mancha»"
    assert esc.bib.movimientos_de(esc.luis) == ()


def test_recoger_una_reserva_da_puntos(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 10))
    esc.bib.reservar(esc.eva, esc.quijote, date(2026, 1, 11))
    esc.bib.devolver(esc.qj1, date(2026, 1, 20))  # Ana: +10; se aparta a Eva.
    esc.bib.prestar(esc.eva, esc.qj1, date(2026, 1, 21))  # Eva la recoge: +5.
    esc.bib.devolver(esc.qj1, date(2026, 2, 1))  # Eva: +10.
    assert [(m.motivo, m.puntos) for m in esc.bib.movimientos_de(esc.eva)] == [
        (MotivoPuntos.RESERVA, 5),
        (MotivoPuntos.DEVOLUCION, 10),
    ]
    assert esc.bib.puntuacion(esc.eva, date(2026, 2, 1)).puntos_uso == 15
    assert esc.bib.movimientos_de(esc.eva, desde=date(2026, 1, 22))[0].motivo is MotivoPuntos.DEVOLUCION


def test_un_motivo_a_cero_no_da_puntos(esc):
    esc.bib.cambiar_fidelidad(puntos_devolucion=0)
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.devolver(esc.qj1, date(2026, 1, 12))
    assert esc.bib.movimientos_de(esc.ana) == ()


# ===================== Beneficios =====================
@pytest.fixture
def pedro(esc):
    """Socio de 2006: 20 años x 25 = 500 puntos en 2026 -> Gran lector (+2 préstamos, +2 renovaciones, +4 días)."""
    socio = socio_antiguo("Pedro", date(2006, 1, 2))
    esc.bib.registrar_socio(socio)
    return socio


def test_el_nivel_suma_beneficios_a_las_condiciones(esc, pedro):
    condiciones = esc.bib.condiciones(pedro, date(2026, 1, 10))
    assert (condiciones.limite_prestamos, condiciones.renovaciones, condiciones.dias_extra_recoger) == (7, 3, 4)
    assert (condiciones.motivo, condiciones.nivel) == ("socio adulto, nivel Gran lector", "Gran lector")
    base = esc.bib.condiciones(esc.ana, date(2026, 1, 10))
    assert (base.limite_prestamos, base.renovaciones, base.dias_extra_recoger, base.motivo) == (5, 1, 0, "socio adulto")


def test_tres_renovaciones_con_su_nivel(esc, pedro):
    esc.bib.prestar(pedro, esc.qj1, date(2026, 1, 10))  # Límite 31/01.
    for limite in (date(2026, 2, 21), date(2026, 3, 14), date(2026, 4, 4)):
        assert esc.bib.renovar(esc.qj1, date(2026, 1, 20)).fecha_limite == limite
    assert esc.bib.motivo_para_no_renovar(esc.bib.prestamo_activo(esc.qj1), date(2026, 1, 20)) == (
        "El préstamo de Don Quijote de la Mancha [QJ-0001] ya se renovó 3 veces, el máximo permitido"
    )


def test_sin_beneficios_mientras_haya_impedimentos(esc, pedro):
    pedro.cargar_multa(Decimal("1.00"))
    condiciones = esc.bib.condiciones(pedro, date(2026, 1, 10))
    assert (condiciones.limite_prestamos, condiciones.renovaciones, condiciones.motivo, condiciones.nivel) == (
        5,
        1,
        "socio adulto",
        None,
    )


def test_dias_extra_para_recoger_una_reserva(esc, pedro):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 10))
    esc.bib.reservar(pedro, esc.quijote, date(2026, 1, 11))
    esc.bib.devolver(esc.qj1, date(2026, 1, 20))
    aviso = esc.bib.aceptar_reserva(pedro, esc.qj1, date(2026, 1, 20))
    assert aviso.fecha_limite == date(2026, 1, 27)  # 3 días de la biblioteca + 4 de su nivel.


def test_cambiar_los_niveles_se_aplica_al_momento(esc, pedro):
    esc.bib.cambiar_fidelidad(niveles=[NivelFidelidad("Socio", 0), NivelFidelidad("Veterano", 500, Beneficios(1))])
    assert esc.bib.condiciones(pedro, date(2026, 1, 10)).limite_prestamos == 6
    assert esc.bib.puntuacion(pedro, date(2026, 1, 10)).nivel.nombre == "Veterano"
    with pytest.raises(ValueError, match="empezar en 0"):
        esc.bib.cambiar_fidelidad(niveles=[NivelFidelidad("Veterano", 500)])
    assert [n.nombre for n in esc.bib.ajustes_fidelidad.niveles] == ["Socio", "Veterano"]


def test_niveles_de_fabrica():
    assert [(n.nombre, n.desde) for n in NIVELES_DE_FABRICA] == [
        ("Lector", 0),
        ("Lector habitual", 150),
        ("Gran lector", 400),
        ("Lector de honor", 700),
    ]

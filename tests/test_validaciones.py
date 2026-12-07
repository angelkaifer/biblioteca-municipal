"""Pruebas de las validaciones comunes, de la zona horaria de Madrid y del día de las operaciones sin conexión."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

import fabricas as f
from biblioteca import utilidades
from biblioteca.aplicacion.servicio import fecha_sin_conexion
from biblioteca.dominio.utilidades import ZONA_HORARIA, fecha_local, fecha_o_hoy, hoy
from biblioteca.dominio.validaciones import (
    validar_decimal,
    validar_email,
    validar_entero,
    validar_fecha,
    validar_rango,
    validar_texto,
    validar_tipo,
)


# ===================== validar_tipo =====================
def test_tipo_correcto_devuelve_el_valor():
    assert validar_tipo(5, int, "El número") == 5
    assert validar_tipo("a", (int, str), "El dato") == "a"


def test_tipo_incorrecto_dice_campo_y_tipos():
    with pytest.raises(TypeError, match="El número debe ser int, no str"):
        validar_tipo("5", int, "El número")
    with pytest.raises(TypeError, match="int o str, no float"):
        validar_tipo(1.5, (int, str), "El dato")


@pytest.mark.parametrize("tipo", [int, (int, Decimal)])
def test_bool_no_pasa_por_int(tipo):
    with pytest.raises(TypeError, match="no bool"):
        validar_tipo(True, tipo, "El número")


def test_bool_pasa_si_se_pide_bool():
    assert validar_tipo(False, bool, "La marca") is False


# ===================== validar_texto =====================
def test_texto_se_devuelve_recortado():
    assert validar_texto("  Quijote  ", "El título") == "Quijote"


@pytest.mark.parametrize("valor", ["", "   ", "\t\n"])
def test_texto_vacio(valor):
    with pytest.raises(ValueError, match="El título no puede estar vacío"):
        validar_texto(valor, "El título")


def test_texto_de_otro_tipo():
    with pytest.raises(TypeError, match="El título debe ser str, no int"):
        validar_texto(3, "El título")


# ===================== números y rangos =====================
@pytest.mark.parametrize(
    ("valor", "minimo", "maximo", "mensaje"),
    [
        (0, 1, 10, "entre 1 y 10, no 0"),
        (11, 1, 10, "entre 1 y 10, no 11"),
        (-1, 0, None, "no puede ser menor que 0, no -1"),
        (5, None, 4, "no puede ser mayor que 4, no 5"),
    ],
)
def test_rango_fuera(valor, minimo, maximo, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        validar_rango(valor, "El valor", minimo, maximo)


@pytest.mark.parametrize("valor", [1, 5, 10])
def test_rango_inclusivo(valor):
    assert validar_rango(valor, "El valor", 1, 10) == valor


def test_entero_comprueba_tipo_y_rango():
    assert validar_entero(3, "Los días", minimo=0) == 3
    with pytest.raises(TypeError):
        validar_entero(3.0, "Los días")
    with pytest.raises(ValueError):
        validar_entero(-1, "Los días", minimo=0)


def test_decimal_rechaza_float_y_negativos():
    assert validar_decimal(Decimal("2.50"), "El importe", minimo=Decimal("0")) == Decimal("2.50")
    with pytest.raises(TypeError, match="debe ser Decimal, no float"):
        validar_decimal(2.5, "El importe")
    with pytest.raises(ValueError, match="menor que 0"):
        validar_decimal(Decimal("-0.01"), "El importe", minimo=Decimal("0"))


# ===================== fechas =====================
def test_fecha_valida():
    assert validar_fecha(date(2026, 1, 10), "La fecha") == date(2026, 1, 10)


def test_fecha_rechaza_datetime_y_texto():
    with pytest.raises(TypeError, match="sin hora"):
        validar_fecha(datetime(2026, 1, 10, 12, 0), "La fecha")
    with pytest.raises(TypeError, match="debe ser date, no str"):
        validar_fecha("2026-01-10", "La fecha")


# ===================== las clases usan las validaciones comunes =====================
def test_mensajes_coherentes_en_las_clases():
    with pytest.raises(TypeError, match="El título debe ser str, no int"):
        f.libro(1, 2000)
    with pytest.raises(TypeError, match="El año debe ser int, no bool"):
        f.libro("Quijote", True)
    with pytest.raises(ValueError, match="El año debe estar entre 1450"):
        f.libro("Quijote", 1200)
    with pytest.raises(ValueError, match="El nombre no puede estar vacío"):
        f.socio("  ")


# ===================== zona horaria de Madrid =====================
def test_zona_horaria_es_madrid():
    assert ZONA_HORARIA == ZoneInfo("Europe/Madrid")


@pytest.mark.parametrize(
    ("instante_utc", "dia_madrid"),
    [
        # Invierno (UTC+1): las 23:30 UTC del 31-dic ya son las 00:30 del 1-ene en Madrid.
        (datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc), date(2027, 1, 1)),
        (datetime(2026, 12, 31, 22, 59, tzinfo=timezone.utc), date(2026, 12, 31)),
        # Verano (UTC+2): las 22:30 UTC del 31-jul ya son las 00:30 del 1-ago.
        (datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc), date(2026, 8, 1)),
        (datetime(2026, 7, 31, 21, 59, tzinfo=timezone.utc), date(2026, 7, 31)),
    ],
)
def test_fecha_local_convierte_a_madrid(instante_utc, dia_madrid):
    assert fecha_local(instante_utc) == dia_madrid


def test_fecha_local_desde_otra_zona():
    nueva_york = datetime(2026, 3, 1, 20, 0, tzinfo=ZoneInfo("America/New_York"))  # 02:00 en Madrid
    assert fecha_local(nueva_york) == date(2026, 3, 2)


def test_fecha_local_rechaza_instantes_sin_zona():
    with pytest.raises(ValueError, match="zona horaria"):
        fecha_local(datetime(2026, 1, 1, 12, 0))
    with pytest.raises(TypeError):
        fecha_local(date(2026, 1, 1))


def test_ahora_utc_lleva_zona():
    assert utilidades.ahora_utc().utcoffset() == timedelta(0)


def test_hoy_es_la_fecha_de_madrid():
    antes = datetime.now(ZONA_HORARIA).date()
    resultado = hoy()
    despues = datetime.now(ZONA_HORARIA).date()
    assert resultado in (antes, despues)  # Tolera cruzar la medianoche durante la prueba.


def _servidor_utc_31_dic_23_30():
    """Simula el reloj del servidor: 23:30 UTC del 31-dic (en Madrid ya es 1-ene)."""
    return datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc)


def test_hoy_no_usa_la_fecha_del_servidor_en_utc(monkeypatch):
    monkeypatch.setattr(utilidades, "ahora_utc", _servidor_utc_31_dic_23_30)
    assert hoy() == date(2027, 1, 1)
    assert fecha_o_hoy(None) == date(2027, 1, 1)


def test_prestamo_sin_fecha_usa_hoy_de_madrid(monkeypatch):
    monkeypatch.setattr(utilidades, "ahora_utc", _servidor_utc_31_dic_23_30)
    biblioteca = f.biblioteca()
    libro, ana = f.libro(), f.socio()
    copia = f.ejemplar(libro)
    biblioteca.agregar_obra(libro)
    biblioteca.agregar_ejemplar(copia)
    biblioteca.registrar_socio(ana)
    prestamo = biblioteca.prestar(ana, copia)
    assert prestamo.fecha_salida == date(2027, 1, 1)
    assert prestamo.fecha_limite == date(2027, 1, 1) + timedelta(days=21)


@pytest.mark.parametrize("valor", ["sin-arroba", "a@b", "dos@@ejemplo.es", "con espacio@ejemplo.es"])
def test_validar_email_rechaza_formas_no_validas(valor):
    with pytest.raises(ValueError, match="nombre@dominio.es"):
        validar_email(valor, "El email")


def test_validar_email_normaliza_y_limita():
    assert validar_email("  Ana@Ejemplo.ES ", "El email") == "ana@ejemplo.es"
    with pytest.raises(ValueError, match="más de 10"):
        validar_email("muy.largo@ejemplo.es", "El email", maximo=10)


# --- día real de una operación hecha sin conexión ---
@pytest.mark.parametrize(
    ("fecha", "resultado"),
    [(None, None), (date(2026, 3, 10), date(2026, 3, 10)), (date(2026, 3, 3), date(2026, 3, 3))],
)
def test_fecha_sin_conexion_admitida(fecha, resultado):
    assert fecha_sin_conexion(fecha, date(2026, 3, 10)) == resultado


@pytest.mark.parametrize(
    ("fecha", "error", "mensaje"),
    [
        (date(2026, 3, 11), ValueError, "futura"),
        (date(2026, 3, 2), ValueError, "últimos 7 días"),
        ("2026-03-05", TypeError, "fecha"),
    ],
)
def test_fecha_sin_conexion_rechazada(fecha, error, mensaje):
    with pytest.raises(error, match=mensaje):
        fecha_sin_conexion(fecha, date(2026, 3, 10))

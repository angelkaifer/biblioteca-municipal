"""Dominio de los avisos: notificaciones, plantillas, ajustes y suscripciones push."""

from datetime import date, datetime, timedelta, timezone

import pytest

import fabricas as f
from biblioteca.dominio.errores import ReglaIncumplida
from biblioteca.dominio.notificaciones import (
    TEXTOS_POR_DEFECTO,
    AjustesAvisos,
    Canal,
    EstadoAviso,
    Notificacion,
    PlantillaAviso,
    SuscripcionPush,
    TipoAviso,
    huecos_de,
    rellenar,
)

AHORA = datetime(2026, 12, 20, 8, 30, tzinfo=timezone.utc)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"


def notificacion(**cambios) -> Notificacion:
    datos = {
        "socio": f.socio(),
        "tipo": TipoAviso.VENCE_PRONTO,
        "canal": Canal.EMAIL,
        "clave": "vence:QJ-1:1:x:email",
        "datos": {"titulo": "El Quijote"},
        "destino": "socio@ejemplo.es",
        "creada": AHORA,
    } | cambios
    return Notificacion(**datos)


# ------------------------------------------------------------ Notificacion
def test_notificacion_nueva_esta_pendiente_para_ya():
    n = notificacion()
    assert n.estado is EstadoAviso.PENDIENTE and n.intentos == 0 and n.proximo_intento == AHORA
    assert n.toca_enviar(AHORA) and not n.toca_enviar(AHORA - timedelta(seconds=1))


def test_los_datos_no_se_pueden_cambiar_desde_fuera():
    n = notificacion()
    with pytest.raises(TypeError):
        n.datos["titulo"] = "Otro"


@pytest.mark.parametrize(
    "cambio, error",
    [
        ({"clave": ""}, ValueError),
        ({"clave": "x" * 201}, ValueError),
        ({"datos": {"titulo": 3}}, TypeError),
        ({"creada": datetime(2026, 12, 20)}, ValueError),
        ({"tipo": "VENCE_PRONTO"}, TypeError),
    ],
)
def test_notificacion_invalida(cambio, error):
    with pytest.raises(error):
        notificacion(**cambio)


def test_reintentos_esperan_1_5_30_y_120_minutos_y_al_quinto_falla():
    n = notificacion()
    instante = AHORA
    for espera in (1, 5, 30, 120):
        n.anotar_fallo("Servidor caído", instante)
        assert n.estado is EstadoAviso.PENDIENTE and n.proximo_intento == instante + timedelta(minutes=espera)
        instante = n.proximo_intento
    n.anotar_fallo("Servidor caído", instante)
    assert n.estado is EstadoAviso.FALLIDA and n.intentos == 5 and n.proximo_intento is None
    assert n.ultimo_error == "Servidor caído"


def test_fallo_definitivo_no_se_reintenta_y_el_personal_puede_reintentarlo():
    n = notificacion()
    n.anotar_fallo("Dirección rechazada", AHORA, definitivo=True)
    assert n.estado is EstadoAviso.FALLIDA and n.intentos == 1
    n.reintentar(AHORA + timedelta(hours=1))
    assert n.estado is EstadoAviso.PENDIENTE and n.intentos == 0 and n.toca_enviar(AHORA + timedelta(hours=1))


def test_enviada_y_descartada_no_admiten_mas_cambios():
    enviada, descartada = notificacion(), notificacion()
    enviada.marcar_enviada(AHORA)
    descartada.descartar("Ya lo ha devuelto")
    assert enviada.enviada == AHORA and descartada.ultimo_error == "Ya lo ha devuelto"
    for n in (enviada, descartada):
        assert not n.toca_enviar(AHORA)
        with pytest.raises(ReglaIncumplida, match="ya está"):
            n.marcar_enviada(AHORA)
        with pytest.raises(ReglaIncumplida, match="Solo se puede reintentar"):
            n.reintentar(AHORA)


def test_el_error_largo_se_recorta():
    n = notificacion()
    n.anotar_fallo("x" * 900, AHORA)
    assert len(n.ultimo_error) == 500


# ------------------------------------------------------------ Plantillas
def test_huecos_y_relleno():
    assert huecos_de("Hola {nombre}, «{titulo}» vence el {fecha_limite}") == ("nombre", "titulo", "fecha_limite")
    assert rellenar("Hola {nombre}", {"nombre": "Ana", "otro": "x"}) == "Hola Ana"
    # Los datos no se vuelven a interpretar: un título con llaves sale tal cual.
    assert rellenar("«{titulo}»", {"titulo": "{nombre}"}) == "«{nombre}»"


def test_todas_las_plantillas_por_defecto_son_validas_y_completas():
    assert set(TEXTOS_POR_DEFECTO) == set(TipoAviso)
    datos = {hueco: f"<{hueco}>" for tipo in TipoAviso for hueco in tipo.huecos}
    for tipo in TipoAviso:
        asunto, cuerpo, push = PlantillaAviso.por_defecto(tipo).componer(datos)
        assert asunto and cuerpo and push and "{" not in cuerpo


def test_plantilla_rechaza_huecos_que_no_existen_para_ese_tipo():
    with pytest.raises(ValueError, match="multa"):
        PlantillaAviso(TipoAviso.VENCE_PRONTO, "Vence {titulo}", "Debes {multa}", "Vence")
    with pytest.raises(ValueError, match="una sola línea"):
        PlantillaAviso(TipoAviso.VENCE_PRONTO, "Vence\n{titulo}", "Texto", "Vence")


def test_el_push_se_recorta_a_120_caracteres():
    plantilla = PlantillaAviso(TipoAviso.VENCE_PRONTO, "Vence", "Texto", "«{titulo}» vence pronto")
    _, _, push = plantilla.componer({"titulo": "A" * 200})
    assert len(push) == 120 and push.endswith("…")


def test_editar_plantilla_es_atomico():
    plantilla = PlantillaAviso.por_defecto(TipoAviso.CARGO)
    asunto = plantilla.asunto
    with pytest.raises(ValueError):
        plantilla.editar(asunto="Cargo nuevo", cuerpo="Hola {codigo}")
    assert plantilla.asunto == asunto
    plantilla.editar(asunto="Cargo de {importe}", activa=False)
    assert plantilla.asunto == "Cargo de {importe}" and not plantilla.activa


# ------------------------------------------------------------ Ajustes
def test_ajustes_de_fabrica_estan_apagados():
    ajustes = AjustesAvisos()
    assert not ajustes.activo and ajustes.activo_desde is None and ajustes.hora_envio == 9
    with pytest.raises(ReglaIncumplida, match="no están activos"):
        ajustes.desde
    assert not ajustes.toca_diaria(date(2026, 12, 20), 12)


def test_activar_fija_el_dia_y_tras_una_pausa_empieza_de_nuevo():
    ajustes = AjustesAvisos()
    ajustes.activar(date(2026, 12, 1))
    ajustes.activar(date(2026, 12, 5))  # Ya activos: no cambia.
    assert ajustes.activo_desde == ajustes.desde == date(2026, 12, 1)
    ajustes.pausar()
    ajustes.activar(date(2026, 12, 10))
    assert ajustes.activo_desde == date(2026, 12, 10)


def test_la_tarea_diaria_va_una_vez_al_dia_desde_la_hora_configurada():
    ajustes = AjustesAvisos()
    ajustes.activar(date(2026, 12, 1))
    assert not ajustes.toca_diaria(date(2026, 12, 20), 8)
    assert ajustes.toca_diaria(date(2026, 12, 20), 9)
    ajustes.anotar_diaria(date(2026, 12, 20))
    assert not ajustes.toca_diaria(date(2026, 12, 20), 23)
    assert ajustes.toca_diaria(date(2026, 12, 21), 9)


@pytest.mark.parametrize("dias, numero", [(0, None), (1, 1), (7, 1), (8, 2), (15, 3), (21, 3), (22, None)])
def test_avisos_de_retraso_cada_7_dias_hasta_3(dias, numero):
    assert AjustesAvisos().numero_de_retraso(dias) == numero


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("hora_envio", 24),
        ("dias_antes_vencimiento", 0),
        ("max_avisos_retraso", 11),
        ("meses_conservar", 0),
        ("pie", "x" * 501),
    ],
)
def test_ajustes_fuera_de_rango(campo, valor):
    with pytest.raises(ValueError):
        AjustesAvisos().editar(**{campo: valor})


# ------------------------------------------------------------ Suscripciones push
def test_suscripcion_valida():
    s = SuscripcionPush(f.socio(), ENDPOINT, "BNcR-clave_publica=", "c2VjcmV0bw", "Android · Chrome", AHORA)
    assert s.endpoint == ENDPOINT and s.id is None


@pytest.mark.parametrize(
    "endpoint, p256dh",
    [("http://inseguro.es/x", "abc"), (ENDPOINT, "con espacios"), ("https://x/" + "a" * 1000, "abc")],
)
def test_suscripcion_invalida(endpoint, p256dh):
    with pytest.raises(ValueError):
        SuscripcionPush(f.socio(), endpoint, p256dh, "auth", "Android", AHORA)

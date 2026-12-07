"""Proceso de avisos: ajustes del entorno, canales que se crean, bucle y comandos."""

import threading

import pytest
from pydantic import ValidationError

import fabricas as f
from biblioteca.api.ajustes import AjustesEnvio
from biblioteca.avisos import __main__ as comandos
from biblioteca.avisos.arranque import crear_canales
from biblioteca.avisos.trabajador import Trabajador
from biblioteca.dominio.notificaciones import Canal
from biblioteca.infraestructura.canales import CanalConsola, CanalEmailSmtp, CanalPush
from biblioteca.infraestructura.sql.cerrojo import cerrojo_exclusivo, numero_de_cerrojo


def ajustes(**cambios) -> AjustesEnvio:
    return AjustesEnvio(_env_file=None, **cambios)


def test_por_defecto_no_hay_canales():
    assert crear_canales(ajustes()) == {}


def test_texto_vacio_es_como_no_tenerlo():
    # Así llegan desde Compose las variables que no están en .env.
    a = ajustes(smtp_usuario="", smtp_clave="", vapid_privada="", vapid_publica="", vapid_contacto="")
    assert a.smtp_usuario is None and a.vapid_privada is None


def test_smtp_y_push():
    a = ajustes(
        correo="smtp",
        smtp_host="smtp.ejemplo.es",
        remitente="avisos@biblioteca.es",
        smtp_usuario="u",
        smtp_clave="clave-muy-secreta",
        vapid_privada="privada",
        vapid_publica="publica",
        vapid_contacto="mailto:a@b.es",
    )
    canales = crear_canales(a)
    assert isinstance(canales[Canal.EMAIL], CanalEmailSmtp) and isinstance(canales[Canal.PUSH], CanalPush)
    assert Canal.PUSH not in crear_canales(a, push=False)  # La API no envía push.
    assert "clave-muy-secreta" not in repr(a)


def test_consola():
    assert isinstance(crear_canales(ajustes(correo="consola"))[Canal.EMAIL], CanalConsola)


@pytest.mark.parametrize(
    "cambios", [{"correo": "smtp"}, {"vapid_privada": "x"}, {"url_publica": "ftp://x"}, {"correo": "carta"}]
)
def test_configuracion_incompleta(cambios):
    with pytest.raises(ValidationError):
        ajustes(**cambios)


def test_claves_push_tienen_el_formato_del_navegador():
    publica, privada = comandos.claves_push()
    assert len(publica) == 87 and publica.startswith("B") and len(privada) == 43


class ServicioFalso:
    def __init__(self):
        self.barridos = self.repartos = 0

    def barrer(self):
        self.barridos += 1
        return 0

    def repartir(self, maximo):
        from biblioteca.aplicacion.avisos import Reparto

        self.repartos += 1
        return Reparto()


def test_barre_cada_5_minutos_y_reparte_siempre():
    servicio, reloj = ServicioFalso(), [0.0]
    from contextlib import nullcontext

    t = Trabajador(lambda: nullcontext(servicio), por_tanda=30, reloj=lambda: reloj[0])
    for segundo in (0, 60, 120, 299, 300, 360):
        reloj[0] = segundo
        t.ronda()
    assert (servicio.barridos, servicio.repartos) == (2, 6)


def test_un_error_no_para_el_bucle(caplog):
    llamadas, parar = [], threading.Event()

    def abrir():
        llamadas.append(1)
        if len(llamadas) == 2:
            parar.set()
        raise RuntimeError("base de datos caída")

    t = Trabajador(abrir, por_tanda=1, cada_reparto=0)
    t.trabajar(parar)
    assert len(llamadas) == 2 and "Error en la ronda" in caplog.text


def test_cerrojo():
    assert numero_de_cerrojo("biblioteca-avisos") == numero_de_cerrojo("biblioteca-avisos")
    motor = f.motor_sql()
    with cerrojo_exclusivo(motor, "prueba") as primero:
        assert primero
        if motor.dialect.name == "postgresql":  # Otro proceso no lo consigue mientras tanto.
            with cerrojo_exclusivo(motor, "prueba") as segundo:
                assert not segundo


def test_cada_ronda_buena_toca_el_latido(tmp_path):
    latido, parar = tmp_path / "latido", threading.Event()
    from contextlib import nullcontext

    servicio = ServicioFalso()
    original = servicio.repartir

    def repartir(maximo):
        parar.set()
        return original(maximo)

    servicio.repartir = repartir
    Trabajador(lambda: nullcontext(servicio), por_tanda=1, cada_reparto=0).trabajar(parar, latido)
    assert latido.exists()

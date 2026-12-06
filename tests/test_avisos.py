"""Servicio de avisos: barrido, reparto, reintentos, código por email, configuración y push.

Fechas calculadas a mano con el escenario común: Ana se lleva QJ-0001 el 01/12/2026 y, como
adulta, lo tiene 21 días: vence el 22/12/2026. La multa de un libro es 0,50 € por día.
Los avisos se activan el 01/12/2026 y la tarea diaria sale a las 9:00 en Madrid.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

import fabricas as f
from biblioteca.aplicacion.avisos import ErrorEnvio, ServicioAvisos, SuscripcionCaducada
from biblioteca.aplicacion.cuentas import ServicioCuentas
from biblioteca.dominio.ejemplares import EstadoFisico
from biblioteca.dominio.errores import NoEncontrado, ReglaIncumplida
from biblioteca.dominio.notificaciones import Canal, EstadoAviso, TipoAviso
from biblioteca.infraestructura.canales import CanalEnMemoria

MADRID = ZoneInfo("Europe/Madrid")
ACTIVACION = date(2026, 12, 1)
URL = "https://biblioteca.ejemplo.es"
ENDPOINT = "https://push.ejemplo.es/movil-ana"


def a_las(dia: date, hora: int = 9, minuto: int = 30) -> datetime:
    """Instante en Madrid (en diciembre, UTC+1)."""
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=MADRID)


@pytest.fixture
def email():
    return CanalEnMemoria(Canal.EMAIL)


@pytest.fixture
def push():
    return CanalEnMemoria(Canal.PUSH)


@pytest.fixture
def avisos(esc, email, push):
    servicio = ServicioAvisos(esc.bib._uow, {Canal.EMAIL: email, Canal.PUSH: push},
                              nombre_biblioteca="Biblioteca del barrio", url_publica=URL + "/",
                              liberar_caducados=esc.bib.liberar_avisos_caducados)
    servicio.cambiar_ajustes(activo=True, hoy=ACTIVACION)
    return servicio


@pytest.fixture
def prestado(esc):
    """Ana se lleva QJ-0001 el 01/12/2026 (vence el 22/12/2026)."""
    return esc.bib.prestar(esc.ana, esc.qj1, ACTIVACION)


def registro(avisos, **filtro):
    with avisos._uow:
        return avisos._uow.notificaciones.listar(**filtro)


# ------------------------------------------------------------ barrido diario
def test_vence_pronto_dos_dias_antes_a_la_hora_configurada(avisos, prestado, email):
    assert avisos.barrer(a_las(date(2026, 12, 20), 8)) == 0  # 8:30 en Madrid: aún no es la hora.
    assert avisos.barrer(a_las(date(2026, 12, 20))) == 1
    assert avisos.barrer(a_las(date(2026, 12, 20), 18)) == 0  # Ya se hizo hoy.
    (n,) = registro(avisos)
    assert (n.tipo, n.canal, n.destino) == (TipoAviso.VENCE_PRONTO, Canal.EMAIL, "socio@ejemplo.es")
    assert n.clave == "vence:QJ-0001:1:2026-12-01:2026-12-22:email"

    assert avisos.repartir(a_las(date(2026, 12, 20))).enviadas == 1
    destino, mensaje = email.enviados[0]
    assert destino == "socio@ejemplo.es"
    assert mensaje.asunto == "Tu préstamo vence el 22/12/2026"
    assert "«Don Quijote de la Mancha» vence el 22/12/2026 (dentro de 2 días)" in mensaje.texto
    assert f"{URL}/mi/" in mensaje.texto and mensaje.enlace == f"{URL}/mi/#/prestamos"
    assert registro(avisos)[0].estado is EstadoAviso.ENVIADA


def test_el_barrido_es_idempotente(avisos, prestado):
    avisos.barrer(a_las(date(2026, 12, 20)))
    with avisos._uow:
        avisos._uow.config_avisos.ajustes().anotar_diaria(date(2026, 12, 19))  # Como si se repitiera el día.
    assert avisos.barrer(a_las(date(2026, 12, 20), 10)) == 0
    assert len(registro(avisos)) == 1


@pytest.mark.parametrize("dia, numero, retraso, multa", [
    (date(2026, 12, 23), 1, 1, "0,50 €"), (date(2026, 12, 30), 2, 8, "4,00 €"), (date(2027, 1, 6), 3, 15, "7,50 €")])
def test_avisos_de_retraso(avisos, prestado, email, dia, numero, retraso, multa):
    avisos.barrer(a_las(dia))
    (n,) = registro(avisos)
    assert n.tipo is TipoAviso.RETRASO and n.clave == f"retraso:QJ-0001:1:2026-12-01:{numero}:email"
    avisos.repartir(a_las(dia))
    texto = email.enviados[0][1].texto
    assert f"lleva {retraso} días de retraso" in texto and f"es de {multa}" in texto


def test_la_secuencia_de_retrasos_dia_a_dia(avisos, prestado):
    dia = date(2026, 12, 21)
    while dia <= date(2027, 1, 20):
        avisos.barrer(a_las(dia))
        dia += timedelta(days=1)
    claves = sorted(n.clave for n in registro(avisos) if n.tipo is TipoAviso.RETRASO)
    assert claves == [f"retraso:QJ-0001:1:2026-12-01:{i}:email" for i in (1, 2, 3)]
    assert [n.creada.date() for n in sorted(registro(avisos), key=lambda n: n.creada)
            if n.tipo is TipoAviso.RETRASO] == [date(2026, 12, 23), date(2026, 12, 30), date(2027, 1, 6)]


def test_no_se_avisa_de_lo_que_ya_pasaba_antes_de_activar(esc, avisos, prestado):
    avisos.cambiar_ajustes(activo=False)
    avisos.cambiar_ajustes(activo=True, hoy=date(2026, 12, 26))
    avisos.barrer(a_las(date(2026, 12, 26)))  # 4 días de retraso: el 1.º tocaba el 23, antes de activar.
    assert registro(avisos) == ()
    avisos.barrer(a_las(date(2026, 12, 30)))  # El 2.º toca hoy.
    assert [n.clave for n in registro(avisos)] == ["retraso:QJ-0001:1:2026-12-01:2:email"]


def test_recordatorios_desactivados_solo_quitan_los_opcionales(esc, avisos, prestado):
    avisos.cambiar_recordatorios(esc.ana, False)
    avisos.barrer(a_las(date(2026, 12, 20)))
    avisos.barrer(a_las(date(2026, 12, 23)))
    assert [n.tipo for n in registro(avisos)] == [TipoAviso.RETRASO]


def test_plantilla_desactivada_no_apunta_nada(avisos, prestado):
    avisos.cambiar_plantilla(TipoAviso.VENCE_PRONTO, activa=False)
    assert avisos.barrer(a_las(date(2026, 12, 20))) == 0


def test_socio_de_baja_no_recibe_avisos(esc, avisos):
    esc.bib.dar_de_baja_socio(esc.ana, ACTIVACION)
    esc.bib.prestar(esc.luis, esc.qj1, ACTIVACION)
    avisos.barrer(a_las(date(2026, 12, 20)))
    assert [n.socio for n in registro(avisos)] == [esc.luis]


def test_pausados_no_apuntan_ni_reparten(avisos, prestado, email):
    avisos.barrer(a_las(date(2026, 12, 20)))
    avisos.cambiar_ajustes(activo=False)
    assert avisos.barrer(a_las(date(2026, 12, 23))) == 0
    assert avisos.repartir(a_las(date(2026, 12, 23))).enviadas == 0 and email.enviados == []
    assert registro(avisos)[0].estado is EstadoAviso.PENDIENTE


# ------------------------------------------------------------ copias apartadas, recoger y cargos
@pytest.fixture
def apartada(esc, prestado):
    """Eva tiene QJ-0002 y Luis, con una multa pendiente, espera El Quijote. Ana devuelve QJ-0001 el 05/12.

    Como Luis no puede llevárselo, la copia se le aparta 3 días (si pudiera, se le prestaría directamente).
    """
    esc.bib.prestar(esc.eva, esc.qj2, ACTIVACION)
    esc.luis.cargar_multa(Decimal("1.00"))
    esc.bib.reservar(esc.luis, esc.quijote, ACTIVACION)
    esc.bib.devolver(esc.qj1, date(2026, 12, 5))
    return esc.bib.aviso_de_ejemplar(esc.qj1)


def test_copia_apartada_se_avisa_en_el_barrido_de_cualquier_hora(esc, avisos, apartada, email):
    assert apartada.fecha_limite == date(2026, 12, 8)
    assert avisos.barrer(a_las(date(2026, 12, 5), 7)) == 1  # No espera a la tarea diaria.
    avisos.repartir(a_las(date(2026, 12, 5), 7))
    _, mensaje = email.enviados[0]
    assert mensaje.asunto == "Te hemos apartado «Don Quijote de la Mancha»"
    assert "Te la guardamos 3 días, hasta el 08/12/2026" in mensaje.texto
    assert mensaje.enlace.endswith("/mi/#/reservas")


def test_recoger_manana(esc, avisos, apartada):
    avisos.barrer(a_las(date(2026, 12, 7)))
    tipos = {n.tipo for n in registro(avisos)}
    assert tipos == {TipoAviso.COPIA_APARTADA, TipoAviso.RECOGER_MANANA}


def test_la_tarea_diaria_libera_las_caducadas_y_avisa_al_siguiente(esc, avisos, apartada):
    esc.bib.reservar(esc.ana, esc.quijote, date(2026, 12, 5))
    esc.ana.cargar_multa(Decimal("1.00"))
    avisos.barrer(a_las(date(2026, 12, 9)))  # A Luis se le pasó el plazo: la copia pasa a Ana.
    apartadas = [n.socio for n in registro(avisos) if n.tipo is TipoAviso.COPIA_APARTADA]
    assert esc.ana in apartadas


def test_prestamo_solo_desde_la_lista_se_avisa(esc, avisos, prestado, email):
    # Eva tiene QJ-0002 y Luis (sin impedimentos) espera: al devolver Ana el 05/12, QJ-0001 se le presta solo.
    esc.bib.prestar(esc.eva, esc.qj2, ACTIVACION)
    esc.bib.reservar(esc.luis, esc.quijote, ACTIVACION)
    esc.bib.devolver(esc.qj1, date(2026, 12, 5))
    nuevo = esc.bib.prestamo_activo(esc.qj1)
    assert nuevo.socio is esc.luis and nuevo.desde_lista and not prestado.desde_lista
    assert avisos.barrer(a_las(date(2026, 12, 5), 7)) == 1
    avisos.repartir(a_las(date(2026, 12, 5), 7))
    _, mensaje = email.enviados[0]
    assert mensaje.asunto == "Ya tienes «Don Quijote de la Mancha»: te lo hemos prestado"
    assert "El plazo de 21 días ya ha empezado: hay que devolverla antes del 26/12/2026" in mensaje.texto
    assert mensaje.enlace.endswith("/mi/#/prestamos")


def test_prestamo_desde_la_lista_devuelto_antes_de_avisar_se_descarta(esc, avisos, prestado):
    esc.bib.prestar(esc.eva, esc.qj2, ACTIVACION)
    esc.bib.reservar(esc.luis, esc.quijote, ACTIVACION)
    esc.bib.devolver(esc.qj1, date(2026, 12, 5))
    avisos.barrer(a_las(date(2026, 12, 5), 7))
    esc.bib.devolver(esc.qj1, date(2026, 12, 5))
    assert avisos.repartir(a_las(date(2026, 12, 5), 8)).descartadas == 1


def test_cargo_por_retraso_al_devolver(esc, avisos, prestado, email):
    esc.bib.devolver(esc.qj1, date(2026, 12, 25))  # 3 días tarde: 1,50 €.
    assert avisos.barrer(a_las(date(2026, 12, 25), 7)) == 1
    avisos.repartir(a_las(date(2026, 12, 25), 7))
    _, mensaje = email.enviados[0]
    assert mensaje.asunto == "Cargo de 1,50 € por «Don Quijote de la Mancha»"
    assert "(3 días de retraso)" in mensaje.texto


def test_cargo_por_copia_danada(esc, avisos, prestado):
    esc.bib.devolver(esc.qj1, date(2026, 12, 10), EstadoFisico.DANADO)
    avisos.barrer(a_las(date(2026, 12, 10), 7))
    (n,) = registro(avisos)
    assert n.datos["motivo"] == "copia dañada: valor de reposición" and n.datos["importe"] == "20,00 €"


def test_devolver_a_tiempo_no_genera_cargo(esc, avisos, prestado):
    esc.bib.devolver(esc.qj1, date(2026, 12, 10))
    assert avisos.barrer(a_las(date(2026, 12, 10), 7)) == 0


# ------------------------------------------------------------ reparto: comprobación antes de enviar
def test_si_ya_lo_devolvio_se_descarta(esc, avisos, prestado, email):
    avisos.barrer(a_las(date(2026, 12, 20)))
    esc.bib.devolver(esc.qj1, date(2026, 12, 20))
    reparto = avisos.repartir(a_las(date(2026, 12, 20)))
    assert reparto.descartadas == 1 and email.enviados == []
    assert registro(avisos)[0].ultimo_error == "Ya lo ha devuelto"


def test_si_lo_renovo_se_descarta_el_vence_pronto(esc, avisos, prestado):
    avisos.barrer(a_las(date(2026, 12, 20)))
    esc.bib.renovar(esc.qj1, date(2026, 12, 20))
    avisos.repartir(a_las(date(2026, 12, 20)))
    assert registro(avisos)[0].ultimo_error == "Lo ha renovado: vence otro día"


def test_si_recogio_la_copia_se_descarta(esc, avisos, apartada):
    avisos.barrer(a_las(date(2026, 12, 5), 7))
    esc.bib.pagar_multa(esc.luis, Decimal("1.00"), date(2026, 12, 5))
    esc.bib.aceptar_reserva(esc.luis, esc.qj1, date(2026, 12, 5))
    assert avisos.repartir(a_las(date(2026, 12, 5), 8)).descartadas == 1


# ------------------------------------------------------------ reparto: fallos y reintentos
def test_fallo_temporal_se_reintenta_al_minuto(avisos, prestado, email):
    ahora = a_las(date(2026, 12, 20))
    avisos.barrer(ahora)
    email.fallo = ErrorEnvio("Servidor de correo caído")
    assert avisos.repartir(ahora).reintentar == 1
    assert avisos.repartir(ahora + timedelta(seconds=30)).reintentar == 0  # Aún no toca.
    email.fallo = None
    assert avisos.repartir(ahora + timedelta(minutes=1)).enviadas == 1
    (n,) = registro(avisos)
    assert n.estado is EstadoAviso.ENVIADA and n.intentos == 1


def test_fallo_definitivo_y_reintento_manual(avisos, prestado, email):
    ahora = a_las(date(2026, 12, 20))
    avisos.barrer(ahora)
    email.fallo = ErrorEnvio("Dirección rechazada", definitivo=True)
    assert avisos.repartir(ahora).fallidas == 1
    (n,) = registro(avisos, estado=EstadoAviso.FALLIDA)
    email.fallo = None
    avisos.reintentar(n.id, ahora)
    assert avisos.repartir(ahora).enviadas == 1


def test_reintentar_solo_fallidas_que_existen(avisos, prestado):
    avisos.barrer(a_las(date(2026, 12, 20)))
    (n,) = registro(avisos)
    with pytest.raises(ReglaIncumplida, match="fallida"):
        avisos.reintentar(n.id)
    with pytest.raises(NoEncontrado):
        avisos.reintentar(999)


def test_reparto_respeta_el_maximo_por_tanda(esc, avisos):
    esc.bib.prestar(esc.ana, esc.qj1, ACTIVACION)
    esc.bib.prestar(esc.luis, esc.qj2, ACTIVACION)
    avisos.barrer(a_las(date(2026, 12, 20)))
    assert avisos.repartir(a_las(date(2026, 12, 20)), maximo=1).enviadas == 1
    assert avisos.repartir(a_las(date(2026, 12, 20)), maximo=1).enviadas == 1


def test_canal_que_falta_descarta(esc, prestado):
    servicio = ServicioAvisos(esc.bib._uow, {}, nombre_biblioteca="B", url_publica=URL)
    servicio.cambiar_ajustes(activo=True, hoy=ACTIVACION)
    assert servicio.barrer(a_las(date(2026, 12, 20))) == 0  # Sin canales no se apunta nada.


# ------------------------------------------------------------ push
def test_push_va_a_todos_los_dispositivos_y_ademas_por_email(esc, avisos, prestado, email, push):
    movil = avisos.suscribir(esc.ana, ENDPOINT, "BNcR", "c2Vj", "Android · Chrome", a_las(ACTIVACION))
    avisos.suscribir(esc.ana, ENDPOINT + "-tablet", "BNcR", "c2Vj", "iPad · Safari", a_las(ACTIVACION))
    assert avisos.barrer(a_las(date(2026, 12, 20))) == 2
    assert avisos.repartir(a_las(date(2026, 12, 20))).enviadas == 2
    assert len(email.enviados) == 1 and [d.endpoint for d, _ in push.enviados] == [ENDPOINT, ENDPOINT + "-tablet"]
    assert push.enviados[0][1].texto_push == "«Don Quijote de la Mancha» vence el 22/12/2026. Toca para renovarlo."
    assert movil in avisos.suscripciones(esc.ana)


def test_dispositivo_caducado_se_borra(esc, avisos, prestado, push):
    avisos.suscribir(esc.ana, ENDPOINT, "BNcR", "c2Vj", "Android", a_las(ACTIVACION))
    avisos.barrer(a_las(date(2026, 12, 20)))
    push.fallos[ENDPOINT] = SuscripcionCaducada()
    avisos.repartir(a_las(date(2026, 12, 20)))
    assert avisos.suscripciones(esc.ana) == ()
    (n,) = registro(avisos, estado=EstadoAviso.DESCARTADA)
    assert n.canal is Canal.PUSH


def test_volver_a_suscribir_el_mismo_movil_lo_sustituye(esc, avisos):
    avisos.suscribir(esc.ana, ENDPOINT, "BNcR", "c2Vj", "Android", a_las(ACTIVACION))
    avisos.suscribir(esc.luis, ENDPOINT, "BNcR", "c2Vj", "Android", a_las(ACTIVACION))  # Mismo móvil, otro socio.
    assert avisos.suscripciones(esc.ana) == ()
    (s,) = avisos.suscripciones(esc.luis)
    with pytest.raises(NoEncontrado):
        avisos.quitar_suscripcion(esc.ana, s.id)
    avisos.quitar_suscripcion(esc.luis, s.id)
    assert avisos.suscripciones(esc.luis) == ()


# ------------------------------------------------------------ código de acceso y prueba
def test_codigo_de_acceso_por_email_sin_guardar_el_codigo(esc, avisos, email):
    claro, codigo = ServicioCuentas(esc.bib._uow, f.CifradorFalso()).dar_codigo_acceso(
        esc.ana, ahora=a_las(date(2026, 12, 6), 14, 30))
    anotada = avisos.enviar_codigo(codigo, claro, a_las(date(2026, 12, 6), 14, 31))
    _, mensaje = email.enviados[0]
    assert claro in mensaje.texto and "hasta el 09/12/2026 a las 14:30" in mensaje.texto
    assert anotada.estado is EstadoAviso.ENVIADA and anotada.datos["codigo"] == "(no se guarda)"
    assert claro not in str(dict(registro(avisos)[0].datos))
    with pytest.raises(ReglaIncumplida, match="no se reenvía"):
        avisos.reintentar(anotada.id)  # Ni siquiera si fallara: hay que dar un código nuevo.


def test_codigo_sin_email_configurado_o_desactivado(esc, avisos):
    claro, codigo = ServicioCuentas(esc.bib._uow, f.CifradorFalso()).dar_codigo_acceso(esc.ana)
    sin_email = ServicioAvisos(esc.bib._uow, {}, nombre_biblioteca="B", url_publica=URL)
    with pytest.raises(ReglaIncumplida, match="no está configurado"):
        sin_email.enviar_codigo(codigo, claro)
    avisos.cambiar_plantilla(TipoAviso.CODIGO_ACCESO, activa=False)
    with pytest.raises(ReglaIncumplida, match="desactivado"):
        avisos.enviar_codigo(codigo, claro)
    assert registro(avisos) == ()


def test_correo_de_prueba_con_pie(avisos, email):
    avisos.cambiar_ajustes(pie="Biblioteca del barrio · C/ Mayor 1")
    avisos.enviar_prueba("marta@biblioteca.es")
    destino, mensaje = email.enviados[0]
    assert destino == "marta@biblioteca.es" and mensaje.texto.endswith("\n\n-- \nBiblioteca del barrio · C/ Mayor 1")


# ------------------------------------------------------------ configuración
def test_ajustes_y_plantillas(avisos):
    ajustes = avisos.cambiar_ajustes(hora_envio=8, dias_antes_vencimiento=3)
    assert (ajustes.hora_envio, ajustes.dias_antes_vencimiento, ajustes.activo) == (8, 3, True)
    with pytest.raises(ValueError, match="ningún cambio"):
        avisos.cambiar_ajustes()
    avisos.cambiar_plantilla(TipoAviso.CARGO, asunto="Tienes un cargo de {importe}")
    plantillas = dict((p.tipo, (p, editada)) for p, editada in avisos.plantillas())
    assert plantillas[TipoAviso.CARGO][0].asunto == "Tienes un cargo de {importe}" and plantillas[TipoAviso.CARGO][1]
    assert not plantillas[TipoAviso.RETRASO][1]
    original = avisos.restaurar_plantilla(TipoAviso.CARGO)
    assert original.asunto == "Cargo de {importe} por «{titulo}»"
    assert not dict((p.tipo, e) for p, e in avisos.plantillas())[TipoAviso.CARGO]


def test_cambiar_plantilla_invalida_no_cambia_nada(avisos):
    with pytest.raises(ValueError):
        avisos.cambiar_plantilla(TipoAviso.CARGO, asunto="Nuevo", cuerpo="{inventado}")
    assert not dict((p.tipo, e) for p, e in avisos.plantillas())[TipoAviso.CARGO]


def test_vista_previa_con_datos_de_ejemplo(avisos):
    mensaje = avisos.vista_previa(TipoAviso.RETRASO, "Vencido: {titulo}", "Hola {nombre}, multa {multa}", "Multa {multa}")
    assert mensaje.asunto == "Vencido: Don Quijote de la Mancha" and mensaje.texto == "Hola Ana, multa 0,60 €"


def test_conservar_borra_el_registro_antiguo(esc, avisos, prestado):
    avisos.cambiar_ajustes(meses_conservar=1)
    avisos.barrer(a_las(date(2026, 12, 20)))
    avisos.repartir(a_las(date(2026, 12, 20)))
    esc.bib.devolver(esc.qj1, date(2026, 12, 21))
    avisos.barrer(a_las(date(2027, 1, 18)))  # 29 días después: se conserva.
    assert len(registro(avisos)) == 1
    avisos.barrer(a_las(date(2027, 1, 20)))  # 31 días: se borra.
    assert registro(avisos) == ()


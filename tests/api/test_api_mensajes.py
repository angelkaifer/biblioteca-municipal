"""API de los avisos: pantalla Mensajes, código de acceso por email, recordatorios y dispositivos push."""

from apoyo import problema
from biblioteca.aplicacion.avisos import ErrorEnvio

URL = "/api/v1"
SUSCRIPCION = {"endpoint": "https://push.ejemplo.es/movil-ana", "keys": {"p256dh": "BNcR", "auth": "c2Vj"},
               "dispositivo": "Android · Chrome"}


# ===================== Código de acceso por email =====================
def test_codigo_de_acceso_tambien_por_email(api):
    respuesta = api.cliente.post(f"{URL}/socios/{api.id_eva}/codigo-acceso", json={"enviar_email": True},
                                 headers=api.marta)
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["email_enviado"] is True and cuerpo["error_email"] is None
    ((destino, mensaje),) = api.correo.enviados
    assert destino == "socio@ejemplo.es" and cuerpo["codigo"] in mensaje.texto
    # El registro dice que se envió, pero no guarda el código.
    (anotado,) = api.cliente.get(f"{URL}/mensajes", headers=api.marta).json()["elementos"]
    assert anotado["tipo"] == "CODIGO_ACCESO" and anotado["estado"] == "ENVIADA"
    assert cuerpo["codigo"] not in str(anotado)


def test_sin_marcar_no_se_envia(api):
    cuerpo = api.cliente.post(f"{URL}/socios/{api.id_eva}/codigo-acceso", headers=api.marta).json()
    assert cuerpo["email_enviado"] is False and api.correo.enviados == []


def test_si_el_email_falla_el_codigo_vale_igual(api):
    api.correo.fallo = ErrorEnvio("El servidor de correo respondió 421")
    cuerpo = api.cliente.post(f"{URL}/socios/{api.id_eva}/codigo-acceso", json={"enviar_email": True},
                              headers=api.marta).json()
    assert cuerpo["codigo"] and cuerpo["email_enviado"] is False
    assert cuerpo["error_email"] == "El servidor de correo respondió 421"


def test_sin_correo_configurado_lo_dice(api):
    api.app.state.canales = {}
    cuerpo = api.cliente.post(f"{URL}/socios/{api.id_eva}/codigo-acceso", json={"enviar_email": True},
                              headers=api.marta).json()
    assert cuerpo["error_email"] == "El envío de email no está configurado en el servidor"


# ===================== Pantalla Mensajes =====================
def test_ajustes_activar_y_resumen(api):
    ajustes = api.cliente.get(f"{URL}/mensajes/ajustes", headers=api.marta).json()
    assert ajustes["activo"] is False and ajustes["hora_envio"] == 9
    respuesta = api.cliente.patch(f"{URL}/mensajes/ajustes", json={"activo": True, "hora_envio": 8},
                                  headers=api.marta)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["activo"] is True and respuesta.json()["activo_desde"] == "2026-03-10"
    resumen = api.cliente.get(f"{URL}/mensajes/resumen", headers=api.marta).json()
    assert resumen == {"activo": True, "canales": ["EMAIL"], "pendientes": 0, "fallidas": 0, "enviadas_semana": 0}


def test_ajustes_invalidos(api):
    problema(api.cliente.patch(f"{URL}/mensajes/ajustes", json={"hora_envio": 24}, headers=api.marta),
             422, "DATO_INVALIDO")
    problema(api.cliente.patch(f"{URL}/mensajes/ajustes", json={}, headers=api.marta), 422, "DATO_INVALIDO")


def test_plantillas_editar_vista_previa_y_restaurar(api):
    plantillas = api.cliente.get(f"{URL}/mensajes/plantillas", headers=api.marta).json()
    assert [p["tipo"] for p in plantillas] == ["VENCE_PRONTO", "RETRASO", "COPIA_APARTADA", "RECORDATORIO_TURNO",
                                               "ULTIMO_DIA_TURNO", "RECOGER_MANANA", "CARGO", "CODIGO_ACCESO",
                                               "ACTIVIDAD_INSCRITO", "PLAZA_ACTIVIDAD", "ACTIVIDAD_CANCELADA",
                                               "RECUERDA_ACTIVIDAD", "VALORAR_ACTIVIDAD",
                                               "BAJA_INACTIVIDAD"]
    cargo = plantillas[6]
    assert "importe" in cargo["huecos"] and cargo["personalizada"] is False and cargo["desactivable"] is False

    editada = api.cliente.patch(f"{URL}/mensajes/plantillas/CARGO", json={"asunto": "Cargo de {importe}"},
                                headers=api.marta).json()
    assert editada["asunto"] == "Cargo de {importe}" and editada["personalizada"] is True
    previa = api.cliente.post(f"{URL}/mensajes/plantillas/CARGO/vista-previa",
                              json={"asunto": "Cargo de {importe}", "cuerpo": "Hola {nombre}", "texto_push": "{motivo}"},
                              headers=api.marta).json()
    assert previa == {"asunto": "Cargo de 0,60 €", "texto": "Hola Ana", "texto_push": "3 días de retraso"}
    original = api.cliente.post(f"{URL}/mensajes/plantillas/CARGO/restaurar", headers=api.marta).json()
    assert original["personalizada"] is False and original["asunto"] == "Cargo de {importe} por «{titulo}»"


def test_hueco_que_no_existe(api):
    respuesta = api.cliente.patch(f"{URL}/mensajes/plantillas/VENCE_PRONTO", json={"cuerpo": "Debes {multa}"},
                                  headers=api.marta)
    assert "multa" in problema(respuesta, 422, "DATO_INVALIDO")["detail"]
    problema(api.cliente.patch(f"{URL}/mensajes/plantillas/OTRO", json={"activa": False}, headers=api.marta),
             422, "DATO_INVALIDO")


def test_correo_de_prueba(api):
    assert api.cliente.post(f"{URL}/mensajes/prueba", json={"para": "marta@biblioteca.es"},
                            headers=api.marta).status_code == 204
    assert api.correo.enviados[0][0] == "marta@biblioteca.es"
    api.correo.fallo = ErrorEnvio("No se pudo hablar con el servidor de correo: TimeoutError")
    problema(api.cliente.post(f"{URL}/mensajes/prueba", json={"para": "marta@biblioteca.es"}, headers=api.marta),
             502, "ENVIO_FALLIDO")


def test_reintentar_un_fallido(api):
    api.correo.fallo = ErrorEnvio("x")
    api.cliente.post(f"{URL}/socios/{api.id_eva}/codigo-acceso", json={"enviar_email": True}, headers=api.marta)
    api.correo.fallo = None
    api.cliente.post(f"{URL}/socios/{api.id_eva}/codigo-acceso", json={"enviar_email": True}, headers=api.marta)
    (enviado,) = api.cliente.get(f"{URL}/mensajes?estado=ENVIADA", headers=api.marta).json()["elementos"]
    problema(api.cliente.post(f"{URL}/mensajes/{enviado['id']}/reintentar", headers=api.marta), 409, "REGLA_INCUMPLIDA")
    problema(api.cliente.post(f"{URL}/mensajes/999/reintentar", headers=api.marta), 404, "NO_ENCONTRADO")


def test_mensajes_es_solo_del_personal(api):
    for metodo, ruta in (("get", "/mensajes"), ("get", "/mensajes/ajustes"), ("get", "/mensajes/plantillas"),
                         ("get", "/mensajes/resumen")):
        problema(getattr(api.cliente, metodo)(f"{URL}{ruta}", headers=api.ana), 403, "PROHIBIDO")
    problema(api.cliente.get(f"{URL}/mensajes"), 401, "NO_AUTENTICADO")


# ===================== Lo del socio =====================
def test_el_socio_ve_sus_mensajes_y_no_los_de_otro(api):
    api.cliente.post(f"{URL}/socios/{api.id_ana}/codigo-acceso", json={"enviar_email": True}, headers=api.marta)
    propios = api.cliente.get(f"{URL}/socios/{api.id_ana}/mensajes", headers=api.ana).json()
    assert propios["total"] == 1 and propios["elementos"][0]["tipo_etiqueta"] == "Código de acceso"
    problema(api.cliente.get(f"{URL}/socios/{api.id_ana}/mensajes", headers=api.luis), 403, "PROHIBIDO")


def test_recordatorios(api):
    respuesta = api.cliente.patch(f"{URL}/socios/{api.id_ana}/recordatorios", json={"activos": False}, headers=api.ana)
    assert respuesta.status_code == 200 and respuesta.json()["recordatorios"] is False
    assert api.cliente.get(f"{URL}/socios/{api.id_ana}", headers=api.ana).json()["recordatorios"] is False
    problema(api.cliente.patch(f"{URL}/socios/{api.id_ana}/recordatorios", json={"activos": True}, headers=api.luis),
             403, "PROHIBIDO")


def test_clave_publica_push(api):
    assert api.cliente.get(f"{URL}/push/clave-publica", headers=api.ana).json() == {"clave": None}
    api.app.state.ajustes = api.app.state.ajustes.model_copy(update={"vapid_publica": "BPublica"})
    assert api.cliente.get(f"{URL}/push/clave-publica", headers=api.ana).json() == {"clave": "BPublica"}
    problema(api.cliente.get(f"{URL}/push/clave-publica"), 401, "NO_AUTENTICADO")


def test_dispositivos_push(api):
    respuesta = api.cliente.post(f"{URL}/socios/{api.id_ana}/push", json=SUSCRIPCION, headers=api.ana)
    assert respuesta.status_code == 201, respuesta.text
    creada = respuesta.json()
    assert creada["dispositivo"] == "Android · Chrome" and "keys" not in creada
    assert [d["id"] for d in api.cliente.get(f"{URL}/socios/{api.id_ana}/push", headers=api.ana).json()] == [creada["id"]]
    problema(api.cliente.delete(f"{URL}/socios/{api.id_ana}/push/{creada['id']}", headers=api.luis), 403, "PROHIBIDO")
    assert api.cliente.delete(f"{URL}/socios/{api.id_ana}/push/{creada['id']}", headers=api.ana).status_code == 204
    assert api.cliente.get(f"{URL}/socios/{api.id_ana}/push", headers=api.ana).json() == []
    problema(api.cliente.delete(f"{URL}/socios/{api.id_ana}/push/{creada['id']}", headers=api.ana), 404, "NO_ENCONTRADO")


def test_suscripcion_no_https(api):
    malo = SUSCRIPCION | {"endpoint": "http://inseguro.es/x"}
    problema(api.cliente.post(f"{URL}/socios/{api.id_ana}/push", json=malo, headers=api.ana), 422, "DATO_INVALIDO")

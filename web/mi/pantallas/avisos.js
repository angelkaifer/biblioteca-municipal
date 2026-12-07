/**
 * Avisos del socio en Mi cuenta: recordatorios opcionales, notificaciones en el móvil
 * (activarlas en este dispositivo, ver y quitar los demás) y los últimos mensajes recibidos.
 *
 * Push en el iPhone: iOS 16.4 o posterior y abrir el portal desde la pantalla de inicio
 * (Compartir → Añadir a pantalla de inicio); en Safari normal no está disponible.
 */

import { api } from "../../comun/api.js";
import { fecha, fechaHora, h, poner } from "../../comun/formato.js";
import { avisar, boton } from "../../comun/ui.js";
import { lista, tarjeta } from "./comunes.js";

const ES_IOS = /iPhone|iPad|iPod/.test(navigator.userAgent)
  || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const ABIERTA_COMO_APP = window.matchMedia?.("(display-mode: standalone)").matches || navigator.standalone === true;

/** Clave pública VAPID (base64url) a bytes, como pide el navegador. */
function aBytes(base64url) {
  const relleno = "=".repeat((4 - (base64url.length % 4)) % 4);
  const binario = atob((base64url + relleno).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(binario, (c) => c.charCodeAt(0));
}

/** "Android · Chrome", "iPhone · Safari"… para que el socio reconozca el dispositivo. */
function describirDispositivo() {
  const ua = navigator.userAgent;
  const sistema = /Android/.test(ua) ? "Android" : /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) || ES_IOS ? "iPad"
    : /Windows/.test(ua) ? "Windows" : /Mac/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux" : "Dispositivo";
  const navegador = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome"
    : /Safari\//.test(ua) ? "Safari" : "Navegador";
  return `${sistema} · ${navegador}`;
}

/** Por qué este navegador no puede recibir notificaciones, o null si puede. */
function motivoSinPush() {
  if (!window.isSecureContext) return "Las notificaciones necesitan que la web de la biblioteca use https.";
  if (ES_IOS && !ABIERTA_COMO_APP) return null; // Se explica con los pasos del iPhone.
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    return "Este navegador no admite notificaciones. Prueba con Chrome, Edge, Firefox o Safari actualizados.";
  }
  return null;
}

async function activarEnEsteDispositivo(socioId) {
  const { clave } = await api.get("/push/clave-publica");
  if (!clave) throw new Error("La biblioteca todavía no ha activado las notificaciones en el móvil.");
  // El permiso se pide justo al pulsar el botón: Safari solo lo permite así.
  const permiso = await Notification.requestPermission();
  if (permiso !== "granted") {
    throw new Error("No has dado permiso. Puedes cambiarlo en los ajustes del navegador para esta web.");
  }
  const registro = await navigator.serviceWorker.register("sw.js", { scope: "./" });
  await navigator.serviceWorker.ready;
  const anterior = await registro.pushManager.getSubscription();
  if (anterior) await anterior.unsubscribe(); // Por si la biblioteca cambió de claves.
  const suscripcion = (await registro.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: aBytes(clave) })).toJSON();
  await api.post(`/socios/${socioId}/push`,
    { endpoint: suscripcion.endpoint, keys: suscripcion.keys, dispositivo: describirDispositivo() });
}

function pasosIphone() {
  return h("div.mensaje.info.pila", null,
    h("strong", null, "En el iPhone, primero añade Mi biblioteca a la pantalla de inicio:"),
    h("ol", null,
      h("li", null, "Toca el botón Compartir de Safari (el cuadrado con la flecha)."),
      h("li", null, "Elige «Añadir a pantalla de inicio»."),
      h("li", null, "Abre Mi biblioteca desde el nuevo icono y vuelve aquí.")),
    h("span.suave", null, "Hace falta iOS 16.4 o posterior."));
}

/**
 * Tarjeta "Avisos" de Mi cuenta.
 * @param {object} socio Socio de la API.
 * @param {object} ctx Contexto del portal.
 */
export async function tarjetaAvisos(socio, ctx) {
  const [dispositivos, mensajes] = await Promise.all([
    api.get(`/socios/${socio.id}/push`), api.get(`/socios/${socio.id}/mensajes`, { limite: 5 }),
  ]);
  const estadoPush = h("div");
  const sinPush = motivoSinPush();
  if (sinPush) poner(estadoPush, h("p.suave", null, sinPush));
  else if (ES_IOS && !ABIERTA_COMO_APP) poner(estadoPush, pasosIphone());
  else {
    poner(estadoPush, boton("Activar avisos en este dispositivo", async () => {
      await activarEnEsteDispositivo(socio.id);
      avisar("Listo: te avisaremos también en este dispositivo");
      ctx.recargar();
    }, "primario"));
  }

  const recordatorios = h("input", { type: "checkbox", checked: socio.recordatorios });
  recordatorios.addEventListener("change", async () => {
    recordatorios.disabled = true;
    try {
      await api.patch(`/socios/${socio.id}/recordatorios`, { activos: recordatorios.checked });
      avisar(recordatorios.checked ? "Recordatorios activados" : "Ya no te enviaremos recordatorios");
    } catch (error) {
      recordatorios.checked = !recordatorios.checked;
      avisar(error.message, "mal");
    } finally {
      recordatorios.disabled = false;
    }
  });

  return tarjeta("Avisos",
    h("p.suave", null, `Te escribimos a ${socio.contacto.email} cuando te apartamos una copia, cuando un préstamo `
      + "se pasa de fecha y si hay un cargo al devolver."),
    h("label.casilla", null, recordatorios, "Recordarme también cuando un préstamo esté a punto de vencer y el día antes "
      + "de que acabe el plazo para recoger una copia"),
    h("h3", null, "En el móvil"),
    lista(dispositivos, (d) => h("div.elemento", null, h("div.fila.separada", null,
      h("div", null, h("span.titulo", null, d.dispositivo), h("div.suave", null, `Desde el ${fecha(d.creada)}`)),
      boton("Quitar", async () => {
        await api.borrar(`/socios/${socio.id}/push/${d.id}`);
        avisar("Ese dispositivo ya no recibirá avisos");
        ctx.recargar();
      }))), "Aún no recibes avisos en ningún dispositivo."),
    estadoPush,
    h("h3", null, "Te hemos escrito"),
    lista(mensajes.elementos.filter((m) => m.estado === "ENVIADA"), (m) => h("div.elemento", null,
      h("span.titulo", null, m.tipo_etiqueta),
      h("span.suave", null, [m.titulo, fechaHora(m.enviada), m.canal === "PUSH" ? "en el móvil" : "por email"]
        .filter(Boolean).join(" · "))), "Todavía no te hemos enviado ningún aviso."));
}

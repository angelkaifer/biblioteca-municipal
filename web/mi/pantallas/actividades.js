/**
 * Actividades en el portal: las del socio (con plaza, en espera o ya celebradas, para valorarlas)
 * y la programación, para apuntarse. Apuntarse y darse de baja es gratis y sin trámites.
 */

import { api, BASE } from "../../comun/api.js";
import { datosActividad } from "../../comun/actividades.js";
import { fecha, h, poner } from "../../comun/formato.js";
import { avisar, boton, dialogoFormulario } from "../../comun/ui.js";
import { lista, ordinal, plural, tarjeta } from "./comunes.js";

/** Enlace para añadir la actividad al calendario del móvil. */
const enlaceCalendario = (a) => h("a.enlace-flecha", { href: `${BASE}/actividades/${a.id}/calendario.ics`, download: "" },
  "Añadir a mi calendario");

function botonBaja(a, ctx, enEspera) {
  return h("button", {
    type: "button",
    onclick: () => dialogoFormulario(enEspera ? "¿Salir de la lista de espera?" : "¿Darte de baja?",
      h("p", null, enEspera
        ? `Dejarás de esperar plaza en «${a.titulo}».`
        : `Tu plaza en «${a.titulo}» pasará a la primera persona de la lista de espera.`),
      () => api.borrar(`/actividades/${a.id}/inscripciones/${ctx.socioId}`),
      { textoBoton: enEspera ? "Salir de la lista" : "Darme de baja", peligro: true })
      .then((r) => { if (r) { avisar(enEspera ? "Has salido de la lista de espera" : "Te has dado de baja"); ctx.recargar(); } }),
  }, enEspera ? "Salir de la lista" : "Darme de baja");
}

/** Formulario de 1 a 5 estrellas con comentario opcional para el personal. */
function valorar(a, ctx) {
  const estrellas = h("fieldset.estrellas-entrada", null, h("legend", null, "¿Qué te pareció?"),
    [1, 2, 3, 4, 5].map((n) => h("label", null,
      h("input", { type: "radio", name: "estrellas", value: n, required: true }),
      h("span", { "aria-hidden": "true" }, "★".repeat(n)), h("span.solo-lector", null, plural(n, "estrella")))));
  return dialogoFormulario(`Valorar «${a.titulo}»`,
    h("div.pila", null, estrellas,
      h("label", null, "Comentario (opcional, solo lo lee el personal)", h("textarea", { name: "comentario", rows: 3, maxlength: 1000 }))),
    (datos) => api.post(`/actividades/${a.id}/valoraciones`, {
      socio_id: ctx.socioId, estrellas: Number(datos.estrellas), comentario: datos.comentario || null,
    }), { textoBoton: "Enviar" })
    .then((r) => { if (r) { avisar("¡Gracias por tu opinión!"); ctx.recargar(); } });
}

/** Una actividad del socio: su situación y lo que puede hacer. */
function elementoMia(m, ctx) {
  const a = m.actividad;
  const pasada = a.empezada || m.asistio !== null;
  let situacion;
  if (a.estado === "CANCELADA") situacion = null;
  else if (m.estado === "EN_ESPERA") situacion = h("span", null, `Estás el ${ordinal(m.puesto_espera)} en la lista de espera. Si se libera una plaza, te avisamos.`);
  else if (m.asistio) situacion = h("span", null, "Viniste. ¡Gracias!");
  else if (m.inasistencia) situacion = h("span.suave", null, "No consta que vinieras. No pasa nada: la próxima vez, si no puedes venir, date de baja para que otra persona aproveche la plaza.");
  else situacion = h("strong", null, "Tienes plaza.");
  return h("div.elemento", null,
    h("span.titulo", null, a.titulo),
    ...datosActividad(a),
    situacion,
    m.estrellas ? h("span.estrellas", null, `Tu valoración: ${"★".repeat(m.estrellas)}`) : null,
    h("div.acciones", null,
      m.puede_valorar ? boton("Valorar", () => valorar(a, ctx), "primario") : null,
      !pasada && a.estado !== "CANCELADA" ? botonBaja(a, ctx, m.estado === "EN_ESPERA") : null,
      !pasada && a.estado !== "CANCELADA" ? enlaceCalendario(a) : null),
    m.puede_valorar ? h("span.suave", null, `Puedes valorarla hasta el ${fecha(m.ultimo_dia_para_valorar)}.`) : null);
}

/** Una actividad de la programación, con el botón de apuntarse si se puede. */
function elementoProgramacion(a, apuntado, ctx) {
  const completa = a.plazas.libres === 0 || a.plazas.en_espera > 0;
  return h("div.elemento", null,
    h("span.titulo", null, a.titulo),
    ...datosActividad(a),
    a.descripcion ? h("p", null, a.descripcion) : null,
    apuntado ? h("span.suave", null, "Ya estás apuntado.") : null,
    !apuntado && a.inscripcion_abierta ? h("div.acciones", null,
      boton(completa ? "Apuntarme a la lista de espera" : "Apuntarme", async () => {
        const i = await api.post(`/actividades/${a.id}/inscripciones`, { socio_id: ctx.socioId });
        avisar(i.estado === "INSCRITO" ? "¡Tienes plaza!" : `Estás el ${ordinal(i.puesto_espera)} en la lista de espera`);
        ctx.recargar();
      }, "primario"), enlaceCalendario(a)) : null,
    !a.con_inscripcion && a.estado !== "CANCELADA" ? h("span.suave", null, "No hace falta apuntarse: ven directamente.") : null);
}

export async function mostrarActividades(contenedor, ctx) {
  const [mias, programacion] = await Promise.all([
    api.get(`/socios/${ctx.socioId}/actividades`), api.get("/actividades", { limite: 50 }),
  ]);
  const apuntadas = new Set(mias.map((m) => m.actividad.id));
  // Primero lo que requiere algo (valorar), luego lo próximo; lo ya pasado al final.
  const orden = (m) => (m.puede_valorar ? 0 : m.actividad.dia >= ctx.biblioteca.hoy ? 1 : 2);
  const ordenadas = [...mias].sort((x, y) => orden(x) - orden(y) || x.actividad.inicio.localeCompare(y.actividad.inicio));
  poner(contenedor,
    h("h1", null, "Actividades"),
    tarjeta("Tus actividades", lista(ordenadas, (m) => elementoMia(m, ctx), "Aún no te has apuntado a ninguna actividad.")),
    tarjeta("Próximas actividades",
      h("p.suave", null, "Son gratis. Si vienes, sumas puntos para tu nivel."),
      lista(programacion.elementos.filter((a) => !a.terminada), (a) => elementoProgramacion(a, apuntadas.has(a.id), ctx),
        "No hay actividades programadas por ahora.")));
}

/**
 * Actividades: programación (crear, editar, duplicar, cancelar), lista para pasar lista e imprimir,
 * asistencia (también de quien viene sin apuntarse, si queda sitio), valoraciones y balance por categoría.
 *
 * Las horas se escriben y se muestran en hora de Madrid. Marcar que vino suma los puntos de la
 * actividad; desmarcarlo los anula (queda apuntado en el historial de puntos del socio).
 */

import { api } from "../../comun/api.js";
import { datosActividad, horario } from "../../comun/actividades.js";
import { chapa, fecha, fechaHora, h, poner } from "../../comun/formato.js";
import { avisar, boton, campo, casilla, dialogoFormulario, paginador, tabla } from "../../comun/ui.js";
import { buscarSocio } from "./comunes.js";

const ESTADOS = { INSCRITO: ["Con plaza", "ok"], EN_ESPERA: ["En espera", "aviso"], BAJA: ["Baja", "apagado"] };
let verPasadas = false;
let desdeLista = 0;

/** Instante ISO → "2026-12-11T18:00" en hora de Madrid (valor de un campo datetime-local). */
function aLocal(iso) {
  const partes = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Madrid", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
  return `${partes.year}-${partes.month}-${partes.day}T${partes.hour}:${partes.minute}`;
}

/** Campos de la ficha, con los valores de `a` (o vacíos para una nueva). */
function camposFicha(a = {}, categorias = []) {
  const lista = h("datalist", { id: "categorias-actividad" }, categorias.map((c) => h("option", { value: c })));
  return h("div.pila", null,
    campo("Título", "titulo", { value: a.titulo ?? "", maxlength: 120, required: true }),
    h("div.rejilla", null,
      campo("Categoría", "categoria", { value: a.categoria ?? "", maxlength: 40, required: true, list: "categorias-actividad" }),
      campo("Lugar", "lugar", { value: a.lugar ?? "", maxlength: 80, required: true }),
      campo("Empieza", "inicio", { type: "datetime-local", value: a.inicio ? aLocal(a.inicio) : "", required: true }),
      campo("Termina", "fin", { type: "datetime-local", value: a.fin ? aLocal(a.fin) : "", required: true }),
      campo("Público", "publico", { value: a.publico ?? "Todos los públicos", maxlength: 60, required: true }),
      campo("Edad mínima", "edad_minima", { type: "number", min: 0, max: 99, value: a.edad_minima ?? 0, required: true }),
      campo("Plazas (vacío = sin límite)", "aforo", { type: "number", min: 1, max: 10000, value: a.plazas?.aforo ?? "" }),
      campo("Cierre de inscripción (horas antes)", "horas_cierre", { type: "number", min: 0, max: 72, value: a.horas_cierre ?? 2, required: true }),
      campo("Puntos por asistir", "puntos_asistencia", { type: "number", min: 0, max: 100, value: a.puntos_asistencia ?? 20, required: true })),
    casilla("Hay que apuntarse (si no, entrada libre)", "con_inscripcion", a.con_inscripcion ?? true),
    campo("Descripción", "descripcion", { type: "textarea", value: a.descripcion ?? "", maxlength: 2000 }),
    campo("Accesibilidad", "accesibilidad", { value: a.accesibilidad ?? "", maxlength: 200,
      placeholder: "Sala accesible en silla de ruedas, bucle magnético…" }),
    lista);
}

/** Datos del formulario para la API: números como números y opcionales vacíos como null. */
function datosFicha(datos) {
  const numero = (v) => (v === undefined ? null : Number(v));
  return {
    ...datos, edad_minima: numero(datos.edad_minima), aforo: numero(datos.aforo), horas_cierre: numero(datos.horas_cierre),
    puntos_asistencia: numero(datos.puntos_asistencia), descripcion: datos.descripcion ?? null,
    accesibilidad: datos.accesibilidad ?? null,
  };
}

// ---------------------------------------------------------------- lista

export async function mostrar(contenedor, ctx) {
  const [pagina, categorias, resumen] = await Promise.all([
    api.get("/actividades", { pasadas: verPasadas, desde: desdeLista, limite: 20 }),
    api.get("/actividades/categorias"), api.get("/actividades/resumen"),
  ]);
  const recargar = () => mostrar(contenedor, ctx);
  const nueva = () => dialogoFormulario("Nueva actividad", camposFicha({}, categorias),
    (datos) => api.post("/actividades", datosFicha(datos)), { textoBoton: "Programar" })
    .then((a) => { if (a) { avisar("Actividad programada"); ctx.ir(`/actividades/${a.id}`); } });
  const cambiarVista = (pasadas) => { verPasadas = pasadas; desdeLista = 0; recargar(); };

  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Actividades"), h("button.primario", { type: "button", onclick: nueva }, "+ Nueva actividad")),
    h("div.fila.pestanas-personal", null,
      h(`button${verPasadas ? "" : ".activa"}`, { type: "button", onclick: () => cambiarVista(false) }, "Próximas"),
      h(`button${verPasadas ? ".activa" : ""}`, { type: "button", onclick: () => cambiarVista(true) }, "Ya celebradas")),
    tabla(["Cuándo", "Actividad", "Categoría", "Lugar", "Plazas", ""], pagina.elementos, (a) => [
      horario(a), h("strong", null, a.titulo), a.categoria, a.lugar,
      a.con_inscripcion ? `${a.plazas.ocupadas}${a.plazas.aforo ? ` de ${a.plazas.aforo}` : ""}`
        + (a.plazas.en_espera ? ` · ${a.plazas.en_espera} en espera` : "") : "Entrada libre",
      a.estado === "CANCELADA" ? chapa("Cancelada", "mal") : "",
    ], (a) => ctx.ir(`/actividades/${a.id}`)),
    paginador(pagina, (desde) => { desdeLista = desde; recargar(); }),
    h("section.tarjeta.pila", null, h("h2", null, "Balance por categoría"),
      h("p.suave", null, "Actividades ya celebradas (sin las canceladas). La media se publica en la web a partir de 3 valoraciones."),
      tabla(["Categoría", "Actividades", "Plazas ocupadas", "Vinieron", "Valoraciones", "Media"], resumen, (r) => [
        r.categoria, r.actividades, r.inscritos, r.asistentes, r.valoraciones,
        r.media ? `★ ${r.media.replace(".", ",")}` : "—"])));
}

// ---------------------------------------------------------------- ficha

/** Pide un socio (carnet o DNI/NIE) y ejecuta la acción con él. */
function conSocio(titulo, explicacion, textoBoton, accion) {
  return dialogoFormulario(titulo,
    h("div.pila", null, h("p", null, explicacion), campo("Carnet o DNI/NIE", "socio", { required: true, autocomplete: "off" })),
    async (datos) => {
      const socio = await buscarSocio(datos.socio || "");
      if (!socio) throw new Error("No hay ningún socio con ese carnet o documento");
      return accion(socio);
    }, { textoBoton });
}

/** Botones "Vino" / "No vino" (pulsado el que está marcado) para quien tiene plaza, desde que empieza. */
function botonesAsistencia(a, i, recargar) {
  if (i.estado !== "INSCRITO" || a.estado === "CANCELADA") return "";
  const marcar = (asistio) => async () => {
    await api.put(`/actividades/${a.id}/asistencia/${i.socio_id}`, { asistio });
    recargar();
  };
  const opcion = (texto, valor) => {
    const b = boton(texto, marcar(valor), i.asistio === valor ? "primario" : "");
    b.setAttribute("aria-pressed", String(i.asistio === valor));
    return b;
  };
  return h("div.fila", null, opcion("Vino", true), opcion("No vino", false));
}

export async function mostrarActividad(contenedor, ctx, { id }) {
  const [a, inscripciones, valoraciones, categorias] = await Promise.all([
    api.get(`/actividades/${id}`), api.get(`/actividades/${id}/inscripciones`),
    api.get(`/actividades/${id}/valoraciones`), api.get("/actividades/categorias"),
  ]);
  const recargar = () => mostrarActividad(contenedor, ctx, { id });
  const viva = a.estado !== "CANCELADA";
  const empezada = a.empezada;
  const conPlaza = inscripciones.filter((i) => i.estado === "INSCRITO");
  const enEspera = inscripciones.filter((i) => i.estado === "EN_ESPERA");

  const acciones = h("div.acciones.no-imprimir", null,
    viva ? h("button", {
      type: "button",
      onclick: () => dialogoFormulario("Editar actividad", camposFicha(a, categorias),
        (datos) => api.patch(`/actividades/${a.id}`, datosFicha(datos))).then((r) => { if (r) { avisar("Guardada"); recargar(); } }),
    }, "Editar") : null,
    h("button", {
      type: "button",
      onclick: () => dialogoFormulario("Otra sesión igual",
        h("div.rejilla", null, campo("Empieza", "inicio", { type: "datetime-local", required: true }),
          campo("Termina", "fin", { type: "datetime-local", required: true })),
        (datos) => api.post(`/actividades/${a.id}/duplicar`, datos), { textoBoton: "Programar" })
        .then((r) => { if (r) { avisar("Nueva sesión programada"); ctx.ir(`/actividades/${r.id}`); } }),
    }, "Duplicar…"),
    a.con_inscripcion && viva && !empezada ? h("button", {
      type: "button",
      onclick: () => conSocio("Apuntar a un socio", "Entra con plaza si queda sitio; si no, a la lista de espera.", "Apuntar",
        (s) => api.post(`/actividades/${a.id}/inscripciones`, { socio_id: s.id })).then((r) => { if (r) { avisar("Apuntado"); recargar(); } }),
    }, "Apuntar a un socio…") : null,
    viva && a.dia <= ctx.biblioteca.hoy ? h("button", {
      type: "button",
      onclick: () => conSocio("Vino sin apuntarse", "Se le apunta y se marca que vino, si queda sitio. Suma los puntos de la actividad.",
        "Marcar que vino", (s) => api.put(`/actividades/${a.id}/asistencia/${s.id}`, { asistio: true }))
        .then((r) => { if (r) { avisar("Asistencia anotada"); recargar(); } }),
    }, "Vino sin apuntarse…") : null,
    h("button", { type: "button", onclick: () => window.print() }, "Imprimir lista"),
    viva && !empezada ? h("button.peligro", {
      type: "button",
      onclick: () => dialogoFormulario("Cancelar la actividad",
        h("div.pila", null, h("p", null, `Se avisará a ${conPlaza.length + enEspera.length} socio(s) con el motivo. No se puede deshacer.`),
          campo("Motivo", "motivo", { required: true, maxlength: 300 })),
        (datos) => api.post(`/actividades/${a.id}/cancelar`, datos), { textoBoton: "Cancelar actividad", peligro: true })
        .then((r) => { if (r) { avisar("Actividad cancelada; se avisará a los apuntados"); recargar(); } }),
    }, "Cancelar…") : null);

  const filas = [...conPlaza, ...enEspera, ...inscripciones.filter((i) => i.estado === "BAJA")];
  poner(contenedor,
    h("div.no-imprimir", null, h("button.enlace", { type: "button", onclick: () => ctx.ir("/actividades") }, "← Actividades")),
    h("div.tarjeta.pila", null,
      h("h1", null, a.titulo),
      ...datosActividad(a),
      a.descripcion ? h("p", null, a.descripcion) : null,
      h("span.suave", null, a.con_inscripcion ? `Inscripción hasta el ${fechaHora(a.cierre_inscripcion)} · ` : "",
        `${a.puntos_asistencia} puntos por asistir`),
      acciones),
    h("div.tarjeta.pila", null,
      h("h2", null, `Lista (${conPlaza.length}${a.plazas.aforo ? ` de ${a.plazas.aforo}` : ""} con plaza`
        + `${enEspera.length ? `, ${enEspera.length} en espera` : ""})`),
      tabla(["", "Socio", "Situación", "Apuntado", empezada ? "Asistencia" : ""], filas, (i) => [
        i.puesto_espera ? `${i.puesto_espera}.º` : "",
        h("a", { href: `#/socios/${i.socio_id}` }, i.socio_nombre),
        h("div.fila", null, chapa(...ESTADOS[i.estado]), i.desde_espera ? h("span.suave", null, "desde la espera") : null),
        fechaHora(i.creada),
        empezada ? botonesAsistencia(a, i, recargar)
          : i.estado !== "BAJA" && viva ? boton("Dar de baja", async () => {
            await api.borrar(`/actividades/${a.id}/inscripciones/${i.socio_id}`);
            avisar(i.estado === "INSCRITO" ? "Baja hecha: la plaza pasa al primero que espera" : "Ha salido de la lista de espera");
            recargar();
          }, "no-imprimir") : "",
      ])),
    h("div.tarjeta.pila.no-imprimir", null,
      h("h2", null, `Valoraciones (${valoraciones.length})`),
      h("p.suave", null, "Los comentarios solo los ve el personal."),
      tabla(["Fecha", "Socio", "Estrellas", "Comentario"], valoraciones, (v) => [
        fecha(v.fecha), v.socio_nombre, h("span.estrellas", null, "★".repeat(v.estrellas)), v.comentario || "—"])));
}

/**
 * Tarjeta de actividades de un socio para su ficha: a qué se apuntó, si vino y sus inasistencias (sin sanción).
 * @param {object[]} actividades Respuesta de /socios/{id}/actividades.
 * @param {object} ctx Contexto.
 */
export function tarjetaActividadesSocio(actividades, ctx) {
  const faltas = actividades.filter((m) => m.inasistencia).length;
  const situacion = (m) => {
    if (m.actividad.estado === "CANCELADA") return chapa("Cancelada", "apagado");
    if (m.estado === "EN_ESPERA") return chapa(`En espera (${m.puesto_espera}.º)`, "aviso");
    if (m.asistio) return chapa("Vino", "ok");
    if (m.inasistencia) return chapa("No vino", "mal");
    return chapa("Con plaza", "info");
  };
  return h("div.tarjeta.pila", null,
    h("h2", null, "Actividades"),
    faltas ? h("p.suave", null, `${faltas} inasistencia(s): tenía plaza y no consta que viniera. Solo informa; no hay sanción.`) : null,
    tabla(["Cuándo", "Actividad", "Situación", "Valoración"], [...actividades].reverse(), (m) => [
      horario(m.actividad), m.actividad.titulo, situacion(m), m.estrellas ? "★".repeat(m.estrellas) : "—",
    ], (m) => ctx.ir(`/actividades/${m.actividad.id}`)));
}

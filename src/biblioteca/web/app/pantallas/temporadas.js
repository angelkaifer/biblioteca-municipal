/**
 * Temporadas del plan de fidelidad: una ruta de retos por trimestre, con premios por el camino.
 *
 * - Los retos salen de un catálogo cerrado (lo que el programa sabe comprobar solo); la biblioteca
 *   pone títulos, cantidades y parámetros (tipo de obra, sección o año).
 * - Puede haber varias rutas por tramos de edad (p. ej. una más corta para pequeños).
 * - Una vez empezada, solo cambian el nombre y el fin: las reglas no cambian a mitad.
 */

import { api } from "../../comun/api.js";
import { chapa, fecha, h, poner } from "../../comun/formato.js";
import { avisar, boton, campo } from "../../comun/ui.js";

// La ruta de ejemplo para empezar (se cambia todo antes de guardar).
const RETOS_EJEMPLO = [
  { titulo: "Descubre un tema nuevo", tipo: "MATERIA_NUEVA", cantidad: 1, parametro: null },
  { titulo: "Prueba otro formato", tipo: "TIPO_OBRA", cantidad: 1, parametro: "revista" },
  { titulo: "Ven a una actividad", tipo: "ASISTENCIAS", cantidad: 1, parametro: null },
  { titulo: "Cuéntanos qué te pareció", tipo: "VALORACIONES", cantidad: 1, parametro: null },
  { titulo: "Un clásico", tipo: "OBRA_ANTERIOR", cantidad: 1, parametro: "1950" },
  { titulo: "Todo a tiempo", tipo: "DEVOLUCIONES_A_TIEMPO", cantidad: 3, parametro: null },
];
const PREMIOS_EJEMPLO = [
  { retos: 1, descripcion: "Sello «Primer paso» de la temporada", puntos: 0 },
  { retos: 2, descripcion: "Tu cartón de la ruta en Mi biblioteca", puntos: 0 },
  { retos: 3, descripcion: "20 puntos de uso", puntos: 20 },
  { retos: 4, descripcion: "Marcapáginas de la temporada, si la biblioteca lo tiene (se recoge en el mostrador)", puntos: 0 },
  { retos: 5, descripcion: "30 puntos de uso", puntos: 30 },
];

/** Próximo trimestre natural a partir de hoy (inicio, fin) en "AAAA-MM-DD". */
function proximoTrimestre(hoy) {
  const [anio, mes] = hoy.split("-").map(Number);
  const primero = Math.floor((mes - 1) / 3) * 3 + 3; // Mes (0-11) que empieza el siguiente trimestre.
  const inicio = new Date(Date.UTC(anio, primero, 1));
  const fin = new Date(Date.UTC(inicio.getUTCFullYear(), inicio.getUTCMonth() + 3, 0));
  return [inicio.toISOString().slice(0, 10), fin.toISOString().slice(0, 10)];
}

function estadoTemporada(t) {
  if (t.terminada) return chapa("Terminada");
  return t.empezada ? chapa("En curso", "ok") : chapa("Programada", "info");
}

/** Ficha de una temporada en la lista. */
function fichaTemporada(t) {
  return h("section.tarjeta.pila", null,
    h("div.fila.separada", null, h("h2", null, t.nombre), estadoTemporada(t)),
    h("p.suave", null, `Del ${fecha(t.inicio)} al ${fecha(t.fin)} · ${t.puntos_final} puntos al completar la ruta`),
    t.rutas.map((r) => h("div.pila", null,
      h("h3", null, `${r.nombre} (${r.edad_maxima === null ? `desde ${r.edad_minima} años` : `${r.edad_minima} a ${r.edad_maxima} años`})`),
      h("ol", null, r.retos.map((x) => h("li", null, h("strong", null, x.titulo), ` — ${x.explicacion}`))))),
    h("h3", null, "Recorrido"),
    h("ul", null, t.premios.map((p) => h("li", null, `${p.retos} retos: ${p.descripcion}${p.puntos ? ` (+${p.puntos})` : ""}`)),
      h("li", null, `Todos: sello de temporada, certificado${t.puntos_final ? ` y ${t.puntos_final} puntos` : ""}`)),
    t.terminada ? null : h("div.acciones", null, h("a.boton", { href: `#/temporadas/${t.id}` }, t.empezada ? "Cambiar nombre o fin" : "Editar")));
}

export async function mostrar(contenedor) {
  const temporadas = await api.get("/temporadas");
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Temporadas"), h("a.boton.primario", { href: "#/temporadas/nueva" }, "+ Nueva temporada")),
    h("p.suave", null, "Cada temporada trae una ruta de retos. Todo se comprueba solo con lo que hace el socio (préstamos, "
      + "devoluciones, actividades y valoraciones): nadie sella nada a mano. La ruta empieza de cero cada temporada; los sellos se quedan."),
    temporadas.length ? temporadas.map(fichaTemporada) : h("p.vacio", null, "Aún no hay temporadas."));
}

// ---------------------------------------------------------------- editor

/** Ajusta el campo del parámetro al tipo de reto elegido. */
function ajustarParametro(fila, vocab, secciones) {
  const tipo = vocab.tipos.find((t) => t.tipo === fila.querySelector("[name=tipo]").value);
  const entrada = fila.querySelector("[name=parametro]");
  const lista = fila.querySelector("datalist");
  const valores = tipo.parametro === "tipo_obra" ? vocab.tipos_obra
    : tipo.parametro === "seccion" ? secciones.map((s) => s.codigo) : [];
  poner(lista, ...valores.map((v) => h("option", { value: v })));
  entrada.disabled = !tipo.parametro;
  entrada.required = Boolean(tipo.parametro);
  if (!tipo.parametro) entrada.value = "";
  entrada.placeholder = { tipo_obra: "revista", seccion: "Código", anio: "1950" }[tipo.parametro] || "—";
}

let contadorListas = 0;

function filaReto(reto, vocab, secciones) {
  const id = `parametros-${++contadorListas}`;
  const fila = h("tr.reto", null,
    h("td", null, h("input", { name: "titulo", value: reto.titulo, maxlength: 80, required: true, "aria-label": "Título" })),
    h("td", null, h("select", { name: "tipo", "aria-label": "Qué se comprueba", onchange: () => ajustarParametro(fila, vocab, secciones) },
      vocab.tipos.map((t) => h("option", { value: t.tipo, selected: t.tipo === reto.tipo }, t.etiqueta)))),
    h("td", null, h("input", { name: "parametro", value: reto.parametro ?? "", maxlength: 12, list: id, "aria-label": "Dato" }),
      h("datalist", { id })),
    h("td", null, h("input", { name: "cantidad", type: "number", min: 1, max: 50, step: 1, value: reto.cantidad, required: true, "aria-label": "Cantidad" })),
    h("td", null, h("button.enlace", { type: "button", onclick: () => fila.remove() }, "Quitar")));
  ajustarParametro(fila, vocab, secciones);
  return fila;
}

function bloqueRuta(ruta, vocab, secciones) {
  const cuerpo = h("tbody", null, ruta.retos.map((r) => filaReto(r, vocab, secciones)));
  const bloque = h("fieldset.ruta.pila", null, h("legend", null, "Ruta"),
    h("div.rejilla", null,
      campo("Nombre de la ruta", "ruta_nombre", { value: ruta.nombre, maxlength: 40, required: true }),
      campo("Edad desde", "edad_minima", { type: "number", min: 0, max: 120, step: 1, value: ruta.edad_minima, required: true }),
      campo("Edad hasta (vacío = sin límite)", "edad_maxima", { type: "number", min: 0, max: 120, step: 1, value: ruta.edad_maxima ?? "" })),
    h("div.tabla-scroll", null, h("table", null,
      h("thead", null, h("tr", null, ["Título para el socio", "Qué se comprueba", "Dato", "Cantidad", ""].map((t) => h("th", null, t)))), cuerpo)),
    h("div.acciones", null,
      h("button", { type: "button", onclick: () => cuerpo.append(filaReto({ titulo: "", tipo: "ASISTENCIAS", cantidad: 1 }, vocab, secciones)) }, "+ Añadir reto"),
      h("button.enlace", { type: "button", onclick: () => bloque.remove() }, "Quitar esta ruta")));
  return bloque;
}

function filaPremio(premio) {
  const fila = h("tr.premio", null,
    h("td", null, h("input", { name: "retos", type: "number", min: 1, max: 12, step: 1, value: premio.retos, required: true, "aria-label": "Retos cumplidos" })),
    h("td", null, h("input", { name: "descripcion", value: premio.descripcion, maxlength: 120, required: true, "aria-label": "Qué se gana" })),
    h("td", null, h("input", { name: "puntos", type: "number", min: 0, max: 100, step: 1, value: premio.puntos, required: true, "aria-label": "Puntos" })),
    h("td", null, h("button.enlace", { type: "button", onclick: () => fila.remove() }, "Quitar")));
  return fila;
}

const valor = (raiz, nombre) => raiz.querySelector(`[name="${nombre}"]`).value.trim();

function leerRutas(formulario) {
  return [...formulario.querySelectorAll("fieldset.ruta")].map((bloque) => ({
    nombre: valor(bloque, "ruta_nombre"),
    edad_minima: Number(valor(bloque, "edad_minima")),
    edad_maxima: valor(bloque, "edad_maxima") === "" ? null : Number(valor(bloque, "edad_maxima")),
    retos: [...bloque.querySelectorAll("tr.reto")].map((f) => ({
      titulo: valor(f, "titulo"), tipo: valor(f, "tipo"), cantidad: Number(valor(f, "cantidad")),
      parametro: valor(f, "parametro") || null,
    })),
  }));
}

function leerPremios(formulario) {
  return [...formulario.querySelectorAll("tr.premio")].map((f) => ({
    retos: Number(valor(f, "retos")), descripcion: valor(f, "descripcion"), puntos: Number(valor(f, "puntos")),
  }));
}

export async function mostrarEditor(contenedor, ctx, { id }) {
  const nueva = !id;
  const [temporada, vocab, secciones] = await Promise.all([
    nueva ? null : api.get(`/temporadas/${id}`), api.get("/temporadas/tipos-reto"), api.get("/secciones"),
  ]);
  const [inicio, fin] = proximoTrimestre(ctx.biblioteca.hoy);
  const t = temporada || {
    nombre: "", inicio, fin, puntos_final: 50, premios: PREMIOS_EJEMPLO,
    rutas: [{ nombre: "Ruta general", edad_minima: 0, edad_maxima: null, retos: RETOS_EJEMPLO }],
  };
  const soloNombreYFin = Boolean(temporada?.empezada);
  const rutas = h("div.pila", null, t.rutas.map((r) => bloqueRuta(r, vocab, secciones)));
  const premios = h("tbody", null, t.premios.map(filaPremio));

  const formulario = h("form.pila", { onsubmit: (e) => e.preventDefault() },
    h("section.tarjeta.pila", null, h("h2", null, "Datos"),
      h("div.rejilla", null,
        campo("Nombre de la temporada", "nombre", { value: t.nombre, maxlength: 80, required: true, placeholder: "Ej.: Ruta lectora de invierno 2027" }),
        campo("Primer día", "inicio", { type: "date", value: t.inicio, required: true, disabled: soloNombreYFin }),
        campo("Último día", "fin", { type: "date", value: t.fin, required: true }),
        campo("Puntos al completar la ruta", "puntos_final", { type: "number", min: 0, max: 200, step: 1, value: t.puntos_final, required: true, disabled: soloNombreYFin }))),
    soloNombreYFin ? h("div.mensaje.info", null, "La temporada ya ha empezado: sus retos y premios no cambian hasta que termine.") : [
      h("section.tarjeta.pila", null, h("h2", null, "Rutas"),
        h("p.suave", null, "Cada socio sigue la primera ruta que encaje con su edad el primer día. Para una sola ruta, deja la edad desde 0 y sin límite."),
        rutas,
        h("button", { type: "button", onclick: () => rutas.append(bloqueRuta({ nombre: "", edad_minima: 0, edad_maxima: null, retos: [] }, vocab, secciones)) }, "+ Añadir ruta")),
      h("section.tarjeta.pila", null, h("h2", null, "Recorrido"),
        h("p.suave", null, "Lo que se gana al cumplir cierto número de retos. Completar la ruta da siempre el sello de temporada, el certificado y los puntos de arriba."),
        h("div.tabla-scroll", null, h("table", null,
          h("thead", null, h("tr", null, ["Retos cumplidos", "Qué se gana", "Puntos", ""].map((x) => h("th", null, x)))), premios)),
        h("button", { type: "button", onclick: () => premios.append(filaPremio({ retos: "", descripcion: "", puntos: 0 })) }, "+ Añadir premio")),
    ],
    h("div.acciones", null,
      h("a", { href: "#/temporadas" }, "Cancelar"),
      boton(nueva ? "Crear temporada" : "Guardar cambios", async () => {
        if (!formulario.reportValidity()) return;
        const datos = { nombre: valor(formulario, "nombre"), fin: valor(formulario, "fin") };
        if (!soloNombreYFin) {
          Object.assign(datos, { inicio: valor(formulario, "inicio"), puntos_final: Number(valor(formulario, "puntos_final")),
            rutas: leerRutas(formulario), premios: leerPremios(formulario) });
        }
        const guardada = nueva ? await api.post("/temporadas", datos) : await api.patch(`/temporadas/${id}`, datos);
        avisar(`Guardada: ${guardada.nombre}`);
        ctx.ir("/temporadas");
      }, "primario")));

  poner(contenedor, h("h1", null, nueva ? "Nueva temporada" : `Editar «${t.nombre}»`), formulario);
}

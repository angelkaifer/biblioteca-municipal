/**
 * Ruta de la temporada en el portal: la tarjeta de Inicio, la página «Tu ruta» y el certificado.
 *
 * Los retos, premios y fechas son datos de cada biblioteca (API /socios/{id}/temporada y
 * /temporadas/actual). Todo se comprueba solo con lo que el socio hace: nadie sella nada a mano.
 */

import { api } from "../../comun/api.js";
import { fecha, h } from "../../comun/formato.js";
import { plural, tarjeta } from "./comunes.js";

/** "3 de 6 retos" con su barra. */
function avance(progreso) {
  const total = progreso.retos.length;
  return [
    h("div.fila.separada", null, h("strong", null, `${progreso.cumplidos} de ${plural(total, "reto")}`),
      h("span.suave", null, `Hasta el ${fecha(progreso.fin)}`)),
    h("progress.nivel", { max: total, value: progreso.cumplidos, "aria-label": `${progreso.cumplidos} de ${total} retos cumplidos` }),
  ];
}

/** Lo que se gana al completar la ruta. */
export function textoFinal(puntos) {
  return `Sello de la temporada y certificado${puntos ? ` + ${plural(puntos, "punto")}` : ""}`;
}

/**
 * Tarjeta de Inicio con la ruta de la temporada, o null si hoy no hay o no es para su edad.
 * @param {object} mia Respuesta de /socios/{id}/temporada.
 */
export function tarjetaRuta(mia) {
  const p = mia.progreso;
  if (!p) return null;
  return h("section.tarjeta.pila.ruta-socio", null,
    h("h2", null, p.nombre),
    ...avance(p),
    h("p", null, p.completada ? "¡Ruta completada! Tu sello ya está en tu colección."
      : `Al completarla: ${textoFinal(p.puntos_final).toLowerCase()}.`),
    h("a.enlace-flecha", { href: "#/ruta" }, p.completada ? "Ver tu ruta y el certificado →" : "Ver tus retos →"));
}

/** Casilla de un reto en el cartón. */
function casillaReto(reto, numero) {
  const cuenta = reto.cantidad > 1 ? `${reto.hecho} de ${reto.cantidad}` : (reto.cumplido ? "Hecho" : "Pendiente");
  return h(reto.cumplido ? "li.casilla-reto.cumplido" : "li.casilla-reto", null,
    h("span.numero-reto", { "aria-hidden": "true" }, reto.cumplido ? "✓" : String(numero)),
    h("div.pila-corta", null,
      h("strong", null, reto.titulo),
      h("span", null, reto.explicacion),
      h("span.suave", null, reto.cumplido ? `Cumplido${reto.cantidad > 1 ? ` (${cuenta})` : ""}` : cuenta)));
}

/** Recorrido: cada casilla de premio y la final, con las alcanzadas marcadas. */
function recorrido(p) {
  const total = p.retos.length;
  const pasos = [
    ...p.premios.map((premio) => ({ retos: premio.retos, texto: premio.descripcion, hecho: premio.alcanzado })),
    { retos: total, texto: textoFinal(p.puntos_final), hecho: p.completada },
  ];
  return h("ol.recorrido", null, pasos.map((paso) => h(paso.hecho ? "li.conseguido" : "li", null,
    h("span.paso", null, plural(paso.retos, "reto")),
    h("span", null, paso.texto),
    paso.hecho ? h("span.chapa.ok", null, "Conseguido") : null)));
}

/** Sellos de temporada (los de años están en «Tu nivel»). */
export function sellosTemporada(sellos) {
  return sellos.length
    ? h("div.fila.sellos", null, sellos.map((s) => h("span.sello.sello-temporada", { title: `Completada el ${fecha(s.fecha)}` }, s.nombre)))
    : h("p.suave", null, "Aún no has completado ninguna temporada.");
}

/** Reglas generales de la ruta, para «Tu ruta» y «Cómo funciona». */
export function comoFuncionaRuta() {
  return h("ul.beneficios", null,
    h("li", null, "Cada temporada (unos tres meses) trae una ruta de retos. Cada reto cumplido avanza una casilla del recorrido."),
    h("li", null, "Se comprueba todo solo con lo que haces en la biblioteca: préstamos, devoluciones, actividades y valoraciones."),
    h("li", null, "Lo conseguido no se pierde. La ruta empieza de cero cada temporada, pero los sellos son para siempre."),
    h("li", null, "Los puntos de la ruta suman a tu nivel y no cuentan para el tope semanal."));
}

export async function mostrarRuta(contenedor, ctx) {
  const mia = await api.get(`/socios/${ctx.socioId}/temporada`);
  const p = mia.progreso;
  if (!p) {
    const actual = await api.get("/temporadas/actual");
    contenedor.append(h("h1", null, "Tu ruta"),
      tarjeta(null, h("p", null, actual
        ? `Ninguna ruta de «${actual.nombre}» es para tu edad.`
        : "Ahora mismo no hay ninguna temporada en marcha. Pronto habrá otra.")),
      tarjeta("Tus sellos de temporada", sellosTemporada(mia.sellos)),
      tarjeta("Cómo funciona", comoFuncionaRuta()));
    return;
  }
  contenedor.append(
    h("h1", null, p.nombre),
    h("p.suave", null, `${p.ruta} · del ${fecha(p.inicio)} al ${fecha(p.fin)}`),
    h("section.tarjeta.pila", null, ...avance(p),
      p.completada ? h("div.mensaje.ok", null, h("strong", null, "¡Ruta completada!"),
        ` El ${fecha(p.sello.fecha)} conseguiste el sello de la temporada.`,
        h("a.enlace-flecha", { href: "#/ruta/certificado" }, "Ver e imprimir tu certificado →")) : null),
    tarjeta("Tus retos", h("ol.carton", { "aria-label": "Retos de la ruta" }, p.retos.map((r, i) => casillaReto(r, i + 1)))),
    tarjeta("El recorrido", recorrido(p),
      h("p.suave", null, "Lo que se recoge en el mostrador (por ejemplo, un marcapáginas) lo pides con tu carnet.")),
    tarjeta("Tus sellos de temporada", sellosTemporada(mia.sellos)),
    tarjeta("Cómo funciona", comoFuncionaRuta()));
}

export async function mostrarCertificado(contenedor, ctx) {
  const [mia, socio] = await Promise.all([api.get(`/socios/${ctx.socioId}/temporada`), api.get(`/socios/${ctx.socioId}`)]);
  const p = mia.progreso;
  if (!p?.completada) {
    contenedor.append(h("h1", null, "Certificado"),
      tarjeta(null, h("p", null, "El certificado aparece cuando completas todos los retos de la ruta."),
        h("a.enlace-flecha", { href: "#/ruta" }, "Volver a tu ruta →")));
    return;
  }
  contenedor.append(
    h("div.acciones.no-imprimir", null,
      h("a", { href: "#/ruta" }, "← Volver a tu ruta"),
      h("button.primario", { type: "button", onclick: () => window.print() }, "Imprimir")),
    h("article.certificado", { "aria-label": "Certificado" },
      h("p.certificado-biblioteca", null, ctx.biblioteca.nombre),
      h("h1", null, "Certificado"),
      h("p", null, "Este certificado reconoce que"),
      h("p.certificado-nombre", null, `${socio.nombre} ${socio.apellidos}`),
      h("p", null, `ha completado la ${p.ruta.toLowerCase()} de «${p.nombre}», cumpliendo ${plural(p.retos.length, "reto")}:`),
      h("ul.certificado-retos", null, p.retos.map((r) => h("li", null, r.titulo))),
      h("p", null, `${ctx.biblioteca.municipio ? `${ctx.biblioteca.municipio}, ` : ""}${fecha(p.sello.fecha)}`),
      h("span.sello.sello-temporada", { "aria-hidden": "true" }, p.nombre)));
}

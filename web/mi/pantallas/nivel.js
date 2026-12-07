/**
 * Plan de fidelidad en el portal: la tarjeta «Tu nivel» de Inicio y la página «Tu nivel y cómo funciona».
 *
 * Todo sale de la API: los puntos, topes y niveles son datos de cada biblioteca.
 * Todos los socios participan desde el alta, sin apuntarse ni pagar nada.
 */

import { api } from "../../comun/api.js";
import { fecha, h } from "../../comun/formato.js";
import { lista, plural, tarjeta } from "./comunes.js";
import { comoFuncionaRuta, sellosTemporada, textoFinal } from "./ruta.js";

/** Barra de avance hacia el siguiente nivel (o llena si está en el más alto). */
function barraNivel(p) {
  if (!p.siguiente) return h("progress.nivel", { max: 1, value: 1, "aria-label": "Nivel más alto alcanzado" });
  const tramo = p.siguiente.desde - p.nivel.desde;
  return h("progress.nivel", {
    max: tramo, value: p.total - p.nivel.desde,
    "aria-label": `${p.total - p.nivel.desde} de ${tramo} puntos hacia ${p.siguiente.nombre}`,
  });
}

/** "Te faltan 120 puntos para «Gran lector»" o que ya está arriba del todo. */
function textoSiguiente(p) {
  return p.siguiente
    ? h("p", null, `Te faltan `, h("strong", null, plural(p.faltan, "punto")), ` para «${p.siguiente.nombre}».`)
    : h("p", null, "Has llegado al nivel más alto. ¡Gracias por tantos años con nosotros!");
}

/** Lo que da un nivel, en una lista corta (o que tiene las condiciones de siempre). */
function listaBeneficios(nivel) {
  return nivel.beneficios.length
    ? h("ul.beneficios", null, nivel.beneficios.map((b) => h("li", null, b)))
    : h("p.suave", null, "Las condiciones de siempre.");
}

/**
 * Tarjeta «Tu nivel» para Inicio.
 * @param {object} p Puntuación de la API (/socios/{id}/fidelidad).
 */
export function tarjetaNivel(p) {
  return h("section.tarjeta.pila.nivel-socio", null,
    h("h2", null, "Tu nivel"),
    h("div.fila.separada", null, h("span.cifra-grande", null, p.nivel.nombre), h("span.suave", null, plural(p.total, "punto"))),
    barraNivel(p),
    textoSiguiente(p),
    h("a.enlace-flecha", { href: "#/nivel" }, "Tus puntos y cómo funciona →"));
}

/** Cómo se ganan los puntos, con los números de esta biblioteca. */
function comoSeGanan(reglas) {
  const formas = [
    reglas.puntos_por_anio ? `${plural(reglas.puntos_por_anio, "punto")} por cada año como socio`
      + (reglas.tope_anios ? ` (cuentan hasta ${plural(reglas.tope_anios, "año")}). Nunca se pierden.` : ".") : null,
    reglas.puntos_devolucion ? `${plural(reglas.puntos_devolucion, "punto")} cada vez que devuelves algo a tiempo y sin cargos.` : null,
    reglas.puntos_reserva ? `${plural(reglas.puntos_reserva, "punto")} cuando recoges una reserva de la lista de espera.` : null,
    "Los puntos que indique cada actividad cuando vienes a ella (los ves en su ficha).",
    reglas.puntos_valoracion ? `${plural(reglas.puntos_valoracion, "punto")} cuando nos cuentas qué te pareció una actividad a la que viniste.` : null,
  ].filter(Boolean);
  return tarjeta("Cómo se ganan los puntos",
    h("p", null, "Participas desde el día que te hiciste socio, sin apuntarte ni pagar nada. Tu nivel suma dos cosas: "
      + "los años que llevas con nosotros y lo que has usado la biblioteca últimamente."),
    h("ul.beneficios", null, formas.map((f) => h("li", null, f))),
    h("p.suave", null, `Los puntos por uso cuentan durante ${plural(reglas.meses_uso, "mes", "meses")}, `
      + `y en una misma semana suman como mucho ${plural(reglas.tope_semanal, "punto")}: premiamos la constancia.`),
    h("p.suave", null, "Los beneficios se suman a tus condiciones de siempre mientras no tengas multas pendientes, "
      + "suspensión ni el carnet caducado. Nunca quitan el turno a nadie."));
}

/** Tabla de niveles con el del socio marcado. */
function tablaNiveles(reglas, actual) {
  return tarjeta("Niveles",
    h("div.lista", null, reglas.niveles.map((n) => h(n.nombre === actual ? "div.elemento.nivel-actual" : "div.elemento", null,
      h("div.fila.separada", null, h("span.titulo", null, n.nombre),
        h("span.suave", null, n.nombre === actual ? "Tu nivel" : `desde ${plural(n.desde, "punto")}`)),
      listaBeneficios(n)))));
}

/** La ruta de la temporada en «Cómo funciona»: sus retos de hoy (los de su ruta, si tiene). */
function rutaDeTemporada(actual, progreso) {
  if (!actual) return tarjeta("Ruta de temporada", comoFuncionaRuta(),
    h("p.suave", null, "Ahora mismo no hay ninguna temporada en marcha."));
  const rutas = progreso ? actual.rutas.filter((r) => r.nombre === progreso.ruta) : actual.rutas;
  return tarjeta(`Ruta de temporada: ${actual.nombre}`,
    h("p.suave", null, `Del ${fecha(actual.inicio)} al ${fecha(actual.fin)}.`),
    comoFuncionaRuta(),
    ...rutas.map((r) => h("div.pila-corta", null,
      rutas.length > 1 || !progreso ? h("h3", null, r.nombre) : null,
      h("ol.beneficios", null, r.retos.map((x) => h("li", null, h("strong", null, x.titulo), `: ${x.explicacion}.`))))),
    h("h3", null, "El recorrido"),
    h("ul.beneficios", null, actual.premios.map((p) => h("li", null, `${plural(p.retos, "reto")}: ${p.descripcion}`)),
      h("li", null, `Todos los retos: ${textoFinal(actual.puntos_final).toLowerCase()}`)),
    progreso ? h("a.enlace-flecha", { href: "#/ruta" }, "Ver cómo vas →") : null);
}

export async function mostrarNivel(contenedor, ctx) {
  const [p, reglas, mia, actual] = await Promise.all([api.get(`/socios/${ctx.socioId}/fidelidad`), api.get("/fidelidad"),
    api.get(`/socios/${ctx.socioId}/temporada`), api.get("/temporadas/actual")]);
  const proximoSello = (Math.floor(p.anios / reglas.anios_por_sello) + 1) * reglas.anios_por_sello;
  contenedor.append(
    h("h1", null, "Tu nivel"),
    h("section.tarjeta.pila.nivel-socio", null,
      h("div.fila.separada", null, h("span.cifra-grande", null, p.nivel.nombre), h("span.suave", null, plural(p.total, "punto"))),
      barraNivel(p),
      textoSiguiente(p),
      h("dl.desglose", null,
        h("dt", null, `Por ${plural(p.anios, "año")} como socio`), h("dd", null, plural(p.puntos_antiguedad, "punto")),
        h("dt", null, `Por lo que has hecho desde el ${fecha(p.uso_desde)}`), h("dd", null, plural(p.puntos_uso, "punto"))),
      h("h3", null, "Lo que te da tu nivel"),
      listaBeneficios(p.nivel)),
    tarjeta("Tus sellos de antigüedad",
      p.sellos.length
        ? h("div.fila.sellos", null, p.sellos.map((anios) => h("span.sello", null, plural(anios, "año"))))
        : null,
      h("p.suave", null, `El próximo, al cumplir ${plural(proximoSello, "año")} como socio.`)),
    tarjeta("Tus sellos de temporada", sellosTemporada(mia.sellos)),
    tarjeta("Tus puntos por uso",
      lista(p.movimientos, (m) => h("div.elemento", null,
        h("div.fila.separada", null, h("span", null, m.detalle), h("strong", null, m.puntos > 0 ? `+${m.puntos}` : String(m.puntos))),
        h("span.suave", null, fecha(m.fecha))), "Aún no tienes puntos por uso en este periodo.")),
    comoSeGanan(reglas),
    rutaDeTemporada(actual, mia.progreso),
    tablaNiveles(reglas, p.nivel.nombre));
}

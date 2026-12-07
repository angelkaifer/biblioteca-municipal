/**
 * Buscar en el catálogo y apuntarse a la lista de espera de lo que está todo prestado.
 *
 * Rutas: "#/buscar?texto=…" resultados y "#/obra/{id}" ficha con dónde está y qué puede hacer el socio.
 */

import { api } from "../../comun/api.js";
import { sitio, sitiosDe } from "../../comun/catalogo.js";
import { TIPOS_OBRA, autoria, chapa, h, poner } from "../../comun/formato.js";
import { avisar, boton, cajaError } from "../../comun/ui.js";
import { elementoAviso, ordinal, plural, tarjeta } from "./comunes.js";
import { botonSalirDeLista } from "./reservas.js";

const RESULTADOS = 20;

function chapaDisponibilidad({ disponibles, total }) {
  if (disponibles) return chapa(`${plural(disponibles, "disponible")}`, "ok");
  return chapa(total ? "Todas prestadas" : "Sin copias", "aviso");
}

function elementoObra(obra) {
  return h("a.elemento.resultado-socio", { href: `#/obra/${obra.id}` },
    h("span.titulo", null, obra.titulo),
    h("span.suave", null, [autoria(obra), obra.anio].filter(Boolean).join(" · ")),
    h("span.fila", null, chapa(TIPOS_OBRA[obra.tipo] || obra.tipo, "info"), chapaDisponibilidad(obra.disponibilidad)));
}

export async function mostrarBuscar(contenedor, ctx, { consulta }) {
  const texto = new URLSearchParams(consulta || "").get("texto") || "";
  const entrada = h("input", {
    name: "texto", value: texto, placeholder: "Título, autor o tema…", "aria-label": "Qué buscas",
    autocomplete: "off", maxlength: 100, enterkeyhint: "search", type: "search",
  });
  const formulario = h("form.buscador-socio", {
    role: "search",
    onsubmit: (e) => {
      e.preventDefault();
      const nuevo = entrada.value.trim();
      if (nuevo) ctx.ir(`/buscar?${new URLSearchParams({ texto: nuevo })}`);
    },
  }, entrada, h("button.primario", { type: "submit" }, "Buscar"));
  const zona = h("div.pila");
  poner(contenedor, h("h1", null, "Buscar"), formulario, zona);
  if (!texto) {
    poner(zona, h("p.suave", null, "Busca por título, autor o tema. Si todo está prestado, pide que te avisemos."));
    setTimeout(() => entrada.focus(), 0);
    return;
  }
  try {
    const pagina = await api.get("/obras", { q: texto, limite: RESULTADOS });
    poner(zona, pagina.elementos.length
      ? [h("p.suave", null, pagina.total > pagina.elementos.length
        ? `Mostrando ${pagina.elementos.length} de ${pagina.total}. Escribe algo más concreto para afinar.`
        : plural(pagina.total, "resultado")),
      tarjeta(null, h("div.lista", null, pagina.elementos.map(elementoObra)))]
      : h("div.mensaje.aviso", null, `No hay resultados para «${texto}». Prueba con otra palabra.`));
  } catch (error) {
    poner(zona, cajaError(error, "No se ha podido buscar"));
  }
}

/** Qué puede hacer el socio con esta obra, según cómo esté y lo que ya tenga pedido. */
function queHacer(obra, ctx, { avisos, reservas, prestamos }) {
  const aviso = avisos.find((a) => a.obra_id === obra.id);
  if (aviso) return h("div.pila", null, h("strong.texto-ok", null, "¡Ya la tienes apartada!"), elementoAviso(aviso, ctx));
  const prestamo = prestamos.find((p) => p.obra_id === obra.id);
  if (prestamo) return h("p.texto-ok", null, "La tienes en préstamo ahora mismo.");
  const reserva = reservas.find((r) => r.obra_id === obra.id);
  if (reserva) {
    return h("div.pila", null,
      h("p", null, `Estás en la lista de espera: vas el ${ordinal(reserva.posicion)} de ${reserva.en_cola}.`),
      botonSalirDeLista(obra.id, ctx));
  }
  const { disponibles, total } = obra.disponibilidad;
  if (disponibles) return h("p", null, "Ven con tu carnet y llévatela del mostrador.");
  if (!total) return h("p.suave", null, "La biblioteca aún no tiene copias de esta obra.");
  return h("div.pila", null,
    h("p", null, "Ahora mismo todas las copias están prestadas o apartadas."),
    boton("Avísame cuando esté libre", async () => {
      const r = await api.post("/reservas", { obra_id: obra.id });
      avisar(`Te hemos apuntado: vas el ${ordinal(r.posicion)} en la lista`);
      ctx.recargar();
    }, "primario"));
}

export async function mostrarObra(contenedor, ctx, { id }) {
  const socio = ctx.socioId;
  const [obra, copias, avisos, reservas, prestamos] = await Promise.all([
    api.get(`/obras/${id}`), api.get(`/obras/${id}/ejemplares`),
    api.get(`/socios/${socio}/avisos`), api.get(`/socios/${socio}/reservas`),
    api.get(`/socios/${socio}/prestamos`, { activos: true }),
  ]);
  const sitios = sitiosDe(copias);
  poner(contenedor, 
    h("button.enlace", { type: "button", onclick: () => history.back() }, "← Volver"),
    h("section.tarjeta.pila", null,
      h("div", null, h("h1", null, obra.titulo), obra.subtitulo ? h("p.suave", null, obra.subtitulo) : null,
        h("p.suave", null, [autoria(obra), obra.anio, TIPOS_OBRA[obra.tipo]].filter(Boolean).join(" · "))),
      h("div.fila", null, chapaDisponibilidad(obra.disponibilidad),
        h("span.suave", null, `Préstamo de ${plural(obra.plazo_prestamo_dias, "día")}`)),
      queHacer(obra, ctx, { avisos, reservas, prestamos }),
      sitios.length ? h("div.ubicacion", null, h("span.suave", null, "Dónde está:"), sitios.map(sitio)) : null,
      obra.materias.length ? h("p.suave", null, `Temas: ${obra.materias.join(", ")}`) : null));
}

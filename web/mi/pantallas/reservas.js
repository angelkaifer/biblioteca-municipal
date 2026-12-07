/**
 * Reservas: copias apartadas para recoger y listas de espera con el puesto del socio.
 */

import { api } from "../../comun/api.js";
import { TIPOS_OBRA, chapa, h, poner } from "../../comun/formato.js";
import { avisar, boton } from "../../comun/ui.js";
import { elementoAviso, lista, ordinal, tarjeta } from "./comunes.js";

/** Botón "Salir de la lista" de una obra. */
export function botonSalirDeLista(obraId, ctx) {
  return boton("Salir de la lista", async () => {
    await api.borrar(`/reservas/${obraId}`);
    avisar("Has salido de la lista de espera");
    ctx.recargar();
  });
}

function elementoReserva(reserva, ctx) {
  return h("div.elemento", null,
    h("a.titulo", { href: `#/obra/${reserva.obra_id}` }, reserva.titulo),
    h("div.fila", null, chapa(TIPOS_OBRA[reserva.tipo] || reserva.tipo, "info"),
      h("span", null, `Vas el ${ordinal(reserva.posicion)} de ${reserva.en_cola} en la lista`)),
    botonSalirDeLista(reserva.obra_id, ctx));
}

export async function mostrarReservas(contenedor, ctx) {
  const id = ctx.socioId;
  const [avisos, reservas] = await Promise.all([api.get(`/socios/${id}/avisos`), api.get(`/socios/${id}/reservas`)]);
  poner(contenedor, 
    h("h1", null, "Reservas"),
    avisos.length ? h("section.tarjeta.pila.destacado", null, h("h2", null, "Para recoger"),
      lista(avisos, (a) => elementoAviso(a, ctx), "")) : null,
    tarjeta("En lista de espera",
      lista(reservas, (r) => elementoReserva(r, ctx), "No estás esperando ninguna obra."),
      h("p.suave", null, "Si todo está prestado, búscalo y pulsa «Avísame cuando esté libre»: te apartamos la primera copia que vuelva.")),
    h("a.enlace-flecha", { href: "#/buscar" }, "Buscar en el catálogo →"));
}

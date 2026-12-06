/**
 * Multas y recibos: lo que se debe, de qué préstamos salió y lo ya pagado.
 */

import { api } from "../../comun/api.js";
import { euros, fecha, h, poner } from "../../comun/formato.js";
import { lista, tarjeta } from "./comunes.js";

export async function mostrarMultas(contenedor, ctx) {
  const id = ctx.socioId;
  const [socio, prestamos, pagos] = await Promise.all([
    api.get(`/socios/${id}`), api.get(`/socios/${id}/prestamos`), api.get(`/socios/${id}/pagos`),
  ]);
  const deuda = Number(socio.multas_pendientes);
  const conCargo = prestamos.filter((p) => p.cargo && Number(p.cargo) > 0).reverse();
  poner(contenedor, 
    h("a.enlace-flecha", { href: "#/cuenta" }, "← Mi cuenta"),
    h("h1", null, "Multas y recibos"),
    h(`section.tarjeta.pila.destacado${deuda > 0 ? ".mal" : ""}`, null,
      h("h2", null, deuda > 0 ? "Debes" : "No debes nada"),
      deuda > 0 ? [h("span.cifra-grande.texto-mal", null, euros(deuda)),
        h("p", null, "Se paga en el mostrador. Mientras haya deuda no puedes llevarte préstamos nuevos ni renovar.")] : null),
    tarjeta("Cargos por devoluciones", lista(conCargo, (p) => h("div.elemento", null,
      h("span.titulo", null, p.titulo),
      h("span", null, `Devuelto el ${fecha(p.fecha_devolucion)}`),
      h("span.texto-mal", null, euros(p.cargo))), "Nunca has tenido cargos.")),
    tarjeta("Recibos", lista([...pagos].reverse(), (p) => h("div.elemento", null,
      h("div.fila.separada", null, h("span.titulo", null, euros(p.importe)), h("span.suave", null, fecha(p.fecha))),
      h("span", null, p.concepto)), "No hay recibos.")));
}

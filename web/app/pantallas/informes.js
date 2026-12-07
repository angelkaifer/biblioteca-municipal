/**
 * Informes: el resumen del día para supervisar (prestadas, retrasos, cobros) y las
 * listas de préstamos abiertos y deudores.
 */

import { api } from "../../comun/api.js";
import { chapa, euros, fecha, h, poner, vencimiento } from "../../comun/formato.js";
import { tabla } from "../../comun/ui.js";

function cifra(titulo, valor, clase = "") {
  return h("div.tarjeta.cifra", null, h("span.suave", null, titulo), h(`strong${clase ? "." + clase : ""}`, null, valor));
}

export async function mostrar(contenedor, ctx) {
  const [prestados, deudores, resumen] = await Promise.all([
    api.get("/informes/prestados"), api.get("/informes/deudores"), api.get("/informes/resumen"),
  ]);
  const conRetraso = prestados.filter((p) => p.dias_retraso > 0).length;
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Informes"), h("span.suave", null, `A ${fecha(ctx.biblioteca.hoy)}`)),
    h("div.cifras", null,
      cifra("Prestadas ahora", prestados.length),
      cifra("Con retraso", conRetraso, conRetraso ? "texto-mal" : "texto-ok"),
      cifra("Cargos generados", euros(resumen.cargos)),
      cifra("Cobrado", euros(resumen.cobrado), "texto-ok"),
      cifra("Pendiente de cobro", euros(resumen.pendiente), Number(resumen.pendiente) > 0 ? "texto-mal" : "")),
    h("div.tarjeta.pila", null, h("h2", null, "Préstamos abiertos (primero los que vencen antes)"),
      tabla(["Copia", "Obra", "Socio", "Vence", ""], prestados, (p) => {
        const v = vencimiento(p.fecha_limite, ctx.biblioteca.hoy);
        return [h("span.mono", null, p.codigo_barras), p.titulo, p.socio_nombre,
          h("div.fila", null, fecha(p.fecha_limite), chapa(v.texto, v.clase)), p.renovaciones ? chapa(p.renovaciones === 1 ? "renovado" : `renovado ×${p.renovaciones}`, "info") : null];
      }, (p) => ctx.ir(`/mostrador/${encodeURIComponent(p.codigo_barras)}`))),
    h("div.tarjeta.pila", null, h("h2", null, "Deudores"),
      tabla(["Socio", "Debe"], deudores, (d) => [d.nombre_completo, h("span.texto-mal", null, euros(d.multas_pendientes))],
        (d) => ctx.ir(`/socios/${d.socio_id}`))));
}

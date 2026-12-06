/**
 * Avisos: copias apartadas esperando a que su socio pase a recogerlas, primero las que
 * caducan antes. Desde aquí se entregan (en el mostrador) o se lanza la tarea diaria
 * que libera los avisos caducados.
 */

import { api } from "../../comun/api.js";
import { chapa, fecha, h, poner, vencimiento } from "../../comun/formato.js";
import { avisar, boton, tabla } from "../../comun/ui.js";

export async function mostrar(contenedor, ctx) {
  const avisos = await api.get("/avisos");
  const caducados = avisos.filter((a) => a.fecha_limite < ctx.biblioteca.hoy).length;
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Avisos"),
      boton(`Liberar caducados${caducados ? ` (${caducados})` : ""}`, async () => {
        const liberados = await api.post("/avisos/liberar-caducados");
        avisar(liberados.length ? `${liberados.length} aviso(s) caducados: las copias pasan al siguiente o quedan libres`
          : "No había avisos caducados");
        await mostrar(contenedor, ctx);
      })),
    h("p.suave", null, "Copias apartadas para un socio de la lista de espera. Si no pasa a recogerla a tiempo, el aviso caduca."),
    h("div.tarjeta", null, tabla(["Copia", "Obra", "Para", "Avisado", "Recoger antes de", ""], avisos, (a) => {
      const v = vencimiento(a.fecha_limite, ctx.biblioteca.hoy);
      return [
        h("span.mono", null, a.codigo_barras),
        a.titulo,
        h("button.enlace", { type: "button", onclick: () => ctx.ir(`/socios/${a.socio_id}`) }, a.socio_nombre),
        fecha(a.fecha),
        h("div.fila", null, fecha(a.fecha_limite), chapa(v.clase === "mal" ? "caducado" : v.texto, v.clase)),
        h("button.enlace", { type: "button", onclick: () => ctx.ir(`/mostrador/${encodeURIComponent(a.codigo_barras)}`) }, "Entregar o renunciar"),
      ];
    })));
}

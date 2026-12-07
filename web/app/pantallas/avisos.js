/**
 * Avisos: copias apartadas por turno de la lista de espera, primero las que caducan antes.
 * El socio tiene unos días para aceptarla y, tras aceptar, otros para recogerla. Desde aquí se
 * entregan (en el mostrador), se cambian los plazos o se lanza la tarea diaria que libera las
 * caducadas.
 */

import { api } from "../../comun/api.js";
import { chapa, fecha, h, poner, vencimiento } from "../../comun/formato.js";
import { avisar, boton, campo, dialogoFormulario, tabla } from "../../comun/ui.js";

export async function mostrar(contenedor, ctx) {
  const [avisos, plazos] = await Promise.all([api.get("/avisos"), api.get("/avisos/plazos")]);
  const caducados = avisos.filter((a) => a.fecha_limite < ctx.biblioteca.hoy).length;
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Avisos"),
      boton(`Liberar caducados${caducados ? ` (${caducados})` : ""}`, async () => {
        const liberados = await api.post("/avisos/liberar-caducados");
        avisar(liberados.length ? `${liberados.length} aviso(s) caducados: las copias pasan al siguiente o quedan libres`
          : "No había avisos caducados");
        await mostrar(contenedor, ctx);
      })),
    h("div.fila.separada", null,
      h("p.suave", null, `Cuando a un socio le toca su turno, tiene ${plazos.dias_para_aceptar} día(s) para aceptar `
        + `(contando ese día) y ${plazos.dias_para_recoger} más para recogerla. El préstamo empieza al entregarla.`),
      h("button", {
        type: "button",
        onclick: () => dialogoFormulario("Plazos de la lista de espera",
          [campo("Días para aceptar (contando el día en que le toca)", "dias_para_aceptar",
            { type: "number", min: 1, max: 14, value: plazos.dias_para_aceptar, required: true }),
          campo("Días para recoger tras aceptar", "dias_para_recoger",
            { type: "number", min: 1, max: 14, value: plazos.dias_para_recoger, required: true })],
          (datos) => api.patch("/avisos/plazos", {
            dias_para_aceptar: Number(datos.dias_para_aceptar), dias_para_recoger: Number(datos.dias_para_recoger),
          })).then((r) => { if (r) { avisar("Plazos guardados: valen para los turnos nuevos"); mostrar(contenedor, ctx); } }),
      }, "Cambiar plazos…")),
    h("div.tarjeta", null, tabla(["Copia", "Obra", "Para", "Le tocó", "Estado", "Plazo hasta", ""], avisos, (a) => {
      const v = vencimiento(a.fecha_limite, ctx.biblioteca.hoy);
      return [
        h("span.mono", null, a.codigo_barras),
        a.titulo,
        h("button.enlace", { type: "button", onclick: () => ctx.ir(`/socios/${a.socio_id}`) }, a.socio_nombre),
        fecha(a.fecha),
        a.estado === "ACEPTADO" ? chapa("Por recoger", "info") : chapa("Por decidir", "aviso"),
        h("div.fila", null, fecha(a.fecha_limite), chapa(v.clase === "mal" ? "caducado" : v.texto, v.clase)),
        h("button.enlace", { type: "button", onclick: () => ctx.ir(`/mostrador/${encodeURIComponent(a.codigo_barras)}`) }, "Entregar o renunciar"),
      ];
    })));
}

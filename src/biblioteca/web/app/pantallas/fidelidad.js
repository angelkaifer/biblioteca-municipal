/**
 * Plan de fidelidad: puntos, topes y niveles de esta biblioteca.
 *
 * Todos los socios participan desde el alta. El nivel suma la antigüedad (puntos por año, con tope)
 * y el uso reciente (devoluciones a tiempo, reservas recogidas). Los cambios se aplican al momento a
 * todos; los puntos ya ganados se conservan. Nadie apunta puntos a mano.
 */

import { api } from "../../comun/api.js";
import { h, poner } from "../../comun/formato.js";
import { avisar, boton, campo, leerFormulario } from "../../comun/ui.js";

// Mismos rangos que valida la API (y la base de datos).
const REGLAS = [
  ["puntos_por_anio", "Puntos por cada año como socio", 0, 100],
  ["tope_anios", "Años de antigüedad que cuentan como mucho", 0, 50],
  ["puntos_devolucion", "Puntos por devolver a tiempo y sin cargo", 0, 100],
  ["puntos_reserva", "Puntos por recoger una reserva de la lista de espera", 0, 100],
  ["puntos_valoracion", "Puntos por valorar una actividad a la que se vino", 0, 100],
  ["tope_semanal", "Puntos de uso que cuentan como mucho en una semana", 1, 1000],
  ["meses_uso", "Meses que cuentan para los puntos de uso", 1, 36],
  ["anios_por_sello", "Un sello de antigüedad cada (años)", 1, 25],
];
const COLUMNAS_NIVEL = [
  ["nombre", "Nombre", { maxlength: 40, required: true }],
  ["desde", "Desde (puntos)", { type: "number", min: 0, step: 1, required: true }],
  ["prestamos_extra", "Préstamos extra", { type: "number", min: 0, max: 5, step: 1, required: true }],
  ["renovaciones_extra", "Renovaciones extra", { type: "number", min: 0, max: 4, step: 1, required: true }],
  ["dias_extra_recoger", "Días extra para recoger", { type: "number", min: 0, max: 7, step: 1, required: true }],
];

/** Fila editable de un nivel. */
function filaNivel(nivel = { nombre: "", desde: "", prestamos_extra: 0, renovaciones_extra: 0, dias_extra_recoger: 0 }) {
  const fila = h("tr.nivel", null,
    COLUMNAS_NIVEL.map(([clave, texto, atributos]) => h("td", null,
      h("input", { name: clave, value: nivel[clave], "aria-label": texto, ...atributos }))),
    h("td", null, h("button.enlace", { type: "button", onclick: () => fila.remove() }, "Quitar")));
  return fila;
}

/** Los niveles tal como están en la tabla. */
function leerNiveles(cuerpo) {
  return [...cuerpo.querySelectorAll("tr.nivel")].map((fila) => Object.fromEntries(COLUMNAS_NIVEL.map(([clave]) => {
    const valor = fila.querySelector(`[name="${clave}"]`).value.trim();
    return [clave, clave === "nombre" ? valor : Number(valor)];
  })));
}

export async function mostrar(contenedor, ctx) {
  const reglas = await api.get("/fidelidad");
  const recargar = () => mostrar(contenedor, ctx);

  const formulario = h("form.pila", { onsubmit: (e) => e.preventDefault() },
    h("div.rejilla", null, REGLAS.map(([clave, texto, min, max]) =>
      campo(texto, clave, { type: "number", min, max, step: 1, value: reglas[clave], required: true }))),
    h("div.acciones", null, boton("Guardar puntos y topes", async () => {
      if (!formulario.reportValidity()) return;
      const datos = Object.fromEntries(Object.entries(leerFormulario(formulario)).map(([k, v]) => [k, Number(v)]));
      await api.patch("/fidelidad", datos);
      avisar("Guardado: se aplica ya a todos los socios");
      recargar();
    }, "primario")));

  const cuerpo = h("tbody", null, reglas.niveles.map((n) => filaNivel(n)));
  const niveles = h("form.pila", { onsubmit: (e) => e.preventDefault() },
    h("div.tabla-scroll", null, h("table", null,
      h("thead", null, h("tr", null, COLUMNAS_NIVEL.map(([, texto]) => h("th", null, texto)), h("th"))), cuerpo)),
    h("div.acciones", null,
      h("button", { type: "button", onclick: () => cuerpo.append(filaNivel()) }, "+ Añadir nivel"),
      boton("Guardar niveles", async () => {
        if (!niveles.reportValidity()) return;
        await api.patch("/fidelidad", { niveles: leerNiveles(cuerpo) });
        avisar("Niveles guardados: se aplican ya a todos los socios");
        recargar();
      }, "primario")));

  poner(contenedor,
    h("h1", null, "Plan de fidelidad"),
    h("p.suave", null, "Todos los socios participan desde el alta, sin apuntarse ni pagar. Su nivel suma la antigüedad "
      + "(puntos por año, que nunca se pierden) y el uso reciente. Los beneficios se suman a sus condiciones mientras no "
      + "tengan multas, suspensión ni el carnet caducado. Nadie apunta puntos a mano: salen solos al devolver y al recoger."),
    h("section.tarjeta.pila", null, h("h2", null, "Puntos y topes"), formulario),
    h("section.tarjeta.pila", null, h("h2", null, "Niveles"),
      h("p.suave", null, "El primero empieza en 0 puntos. Cada nivel da al menos lo mismo que el anterior. "
        + "Los cambios se aplican al momento: un socio puede subir o bajar de nivel al guardar."),
      niveles));
}

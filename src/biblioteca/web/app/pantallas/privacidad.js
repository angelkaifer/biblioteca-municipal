/**
 * Protección de datos: plazos de conservación, texto informativo, lo hecho en los últimos 30 días
 * y lo que queda pendiente (bajas con deuda sin anonimizar, menores sin tutor).
 *
 * Los plazos se aplican solos una vez al día (proceso de avisos), aunque los avisos estén en pausa.
 */

import { api } from "../../comun/api.js";
import { fecha, h, poner } from "../../comun/formato.js";
import { bloqueInformacion, imprimirInformacion } from "../../comun/privacidad.js";
import { avisar, boton, campo, dialogoFormulario, leerFormulario, tabla } from "../../comun/ui.js";

/** Número o null (campo vacío = sin límite). */
const numeroOVacio = (valor) => (valor === undefined ? null : Number(valor));

export async function mostrar(contenedor, ctx) {
  const [estado, info] = await Promise.all([api.get("/privacidad"), api.get("/privacidad/informacion")]);
  const a = estado.ajustes;
  const recargar = () => mostrar(contenedor, ctx);

  const plazos = h("form.pila", { onsubmit: (e) => e.preventDefault() },
    h("div.rejilla", null,
      campo("Meses tras la baja hasta anonimizar (0 = al día siguiente)", "meses_anonimizar_baja",
        { type: "number", min: 0, max: 72, step: 1, value: a.meses_anonimizar_baja, required: true }),
      campo("Meses de historial de préstamos ligado al socio (vacío = sin límite)", "meses_historial",
        { type: "number", min: 12, max: 240, step: 1, value: a.meses_historial ?? "" }),
      campo("Años con el carnet caducado hasta la baja (vacío = nunca)", "anios_carnet_caducado",
        { type: "number", min: 1, max: 20, step: 1, value: a.anios_carnet_caducado ?? "" }),
      campo("Meses que se guarda el registro de auditoría", "meses_auditoria",
        { type: "number", min: 6, max: 120, step: 1, value: a.meses_auditoria, required: true }),
      campo("Contacto del delegado de protección de datos", "contacto_dpd",
        { value: a.contacto_dpd || "", maxlength: 300, placeholder: "dpd@ayuntamiento.es" })),
    campo("Texto informativo para el socio (vacío = el de por defecto)", "texto_informativo",
      { type: "textarea", rows: 9, maxlength: 8000, value: a.texto_informativo || "", placeholder: a.texto_por_defecto }),
    h("div.acciones", null, boton("Guardar", async () => {
      if (!plazos.reportValidity()) return;
      const datos = leerFormulario(plazos);
      await api.patch("/privacidad", {
        meses_anonimizar_baja: Number(datos.meses_anonimizar_baja),
        meses_historial: numeroOVacio(datos.meses_historial),
        anios_carnet_caducado: numeroOVacio(datos.anios_carnet_caducado),
        meses_auditoria: Number(datos.meses_auditoria),
        contacto_dpd: datos.contacto_dpd || null, texto_informativo: datos.texto_informativo || null,
      });
      avisar("Guardado");
      recargar();
    }, "primario")));

  const aplicar = boton("Aplicar los plazos ahora", async () => {
    const hecho = await dialogoFormulario("Aplicar los plazos ahora",
      h("p", null, "Se anonimiza a quien toca, se desliga el historial antiguo y se borran los códigos caducados "
        + "y los apuntes de auditoría antiguos. "
        + "No se puede deshacer. Se hace sola cada día: úsalo solo si acabas de acortar un plazo."),
      () => api.post("/privacidad/aplicar"), { textoBoton: "Aplicar", peligro: true });
    if (!hecho) return;
    avisar(`${hecho.anonimizados} anonimizados, ${hecho.prestamos_desligados} préstamos desligados, `
      + `${hecho.codigos_borrados} códigos y ${hecho.apuntes_borrados} apuntes de auditoría borrados, `
      + `${hecho.bajas_por_caducidad} bajas por carnet caducado`);
    recargar();
  });

  const filaSocio = (s) => [s.nombre_completo, fecha(s.baja_el), s.anonimizado_el ? fecha(s.anonimizado_el) : "—",
    s.deuda ? h("span.texto-mal", null, "Debe dinero: cóbralo o condónalo") : "—"];

  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Protección de datos"),
      h("div.acciones", null, boton("Imprimir hoja informativa", imprimirInformacion), aplicar)),
    h("p.suave", null, "Lo que se guarda de cada socio y durante cuánto tiempo. Los plazos se aplican solos una vez al día. "
      + `Última vez: ${a.ultima_ejecucion ? fecha(a.ultima_ejecucion) : "aún no"}. `
      + `El registro de avisos se guarda ${estado.meses_notificaciones} meses (se cambia en Mensajes).`),
    h("div.tarjeta.pila", null, h("h2", null, "Plazos y texto informativo"), plazos),
    h("div.tarjeta.pila", null, h("h2", null, "Cómo lo verá el socio"), bloqueInformacion(info)),
    h("div.tarjeta.pila", null, h("h2", null, "Pendiente de anonimizar"),
      h("p.suave", null, "Socios de baja cuyo plazo ya pasó pero siguen con datos, normalmente por una deuda."),
      tabla(["Socio", "Baja", "Anonimizado", ""], estado.pendientes, filaSocio, (s) => ctx.ir(`/socios/${s.id}`))),
    h("div.tarjeta.pila", null, h("h2", null, "Menores de 14 sin tutor"),
      h("p.suave", null, "Inscritos antes de exigirlo. Completa los datos de su madre, padre o tutor en su ficha."),
      tabla(["Socio"], estado.sin_tutor, (s) => [s.nombre_completo], (s) => ctx.ir(`/socios/${s.id}`))),
    h("div.tarjeta.pila", null, h("h2", null, "Anonimizados en los últimos 30 días"),
      tabla(["Socio", "Baja", "Anonimizado", ""], estado.anonimizados_recientes, filaSocio)));
}

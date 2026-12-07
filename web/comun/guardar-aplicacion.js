/**
 * Registro del service worker que guarda la aplicación para abrirla sin servidor
 * (vista del personal y quiosco; ver sw-guardar.js).
 */

/**
 * Registra el service worker y le pasa los ficheros ya cargados (HTML, módulos, estilos).
 * Solo funciona en HTTPS o localhost; si no, no hace nada.
 * @param {string} [ruta] Service worker, relativo a la página.
 */
export async function guardarParaSinConexion(ruta = "sw.js") {
  if (!("serviceWorker" in navigator)) return;
  try {
    const registro = await navigator.serviceWorker.register(ruta);
    await navigator.serviceWorker.ready;
    const ficheros = [location.href.split("#")[0], ...performance.getEntriesByType("resource").map((r) => r.name)]
      .filter((url) => url.startsWith(location.origin) && !new URL(url).pathname.startsWith("/api/"));
    (registro.active || navigator.serviceWorker.controller)?.postMessage({ guardar: ficheros });
  } catch {
    // Sin service worker (p. ej. HTTP en la red local): sigue funcionando mientras la pestaña esté abierta.
  }
}

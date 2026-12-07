/**
 * Service worker de la vista del personal: guarda la aplicación para abrirla sin conexión
 * con el servidor y seguir en el mostrador sin conexión (ver ../comun/sw-guardar.js).
 */

importScripts("../comun/sw-guardar.js");
guardarAplicacion("biblioteca-personal-v1");

# Manual de uso

Guía para poner en marcha la biblioteca y para el trabajo de cada día. La instalación del servidor está
en [despliegue.md](despliegue.md); el detalle de cada pantalla, en [interfaz.md](interfaz.md).

## 1. Primer arranque

1. **Instala el servidor** con Docker (ver [despliegue.md](despliegue.md)) y crea el primer administrador:

   ```bash
   docker compose run --rm api python -m biblioteca.api crear-personal --nombre "Marta Gil" --email marta@biblioteca.es
   ```

   Pide la contraseña sin mostrarla. No hay ninguna cuenta ni contraseña de fábrica.
2. **Entra** en `http://servidor:8000/` con esa cuenta. Para el resto de puestos y móviles de la red, activa
   el perfil `https` (necesario para las notificaciones en el móvil y para guardar la aplicación sin conexión).
3. **Personal** (solo administradores): da de alta a cada bibliotecario. Recibe una contraseña provisional
   que tendrá que cambiar al entrar por primera vez.
4. **Secciones**: crea las zonas de la biblioteca (código del tejuelo, nombre, planta y lugar). Las copias se
   colocan en una sección, y si una sección se muda basta con editarla una vez.
5. **Catálogo**: da de alta las obras y sus copias. «Rellenar desde ISBN» trae los datos de la Biblioteca
   Nacional o de Open Library. Para cargar un catálogo entero, usa el importador
   ([importacion.md](importacion.md)), que simula antes de aplicar.
6. **Mensajes**: configura el correo, revisa las plantillas y pulsa «Activar avisos». Solo se avisa de lo que
   ocurra a partir de ese día.
7. **Privacidad**: revisa los plazos de conservación, el texto informativo y los datos del delegado de
   protección de datos. Rellena el registro de actividades de tratamiento con la plantilla de
   [privacidad.md](privacidad.md).
8. **Fidelidad** y **Temporadas** (opcional): ajusta niveles y topes, y programa la ruta de retos del
   trimestre.

## 2. Socios

- **Alta**: pantalla **Socios** → «+ Inscribir socio». Con menos de 14 años hacen falta los datos de la madre, el padre o
  el tutor legal, y los avisos le llegan a él.
- **Acceso al portal**: en la ficha del socio, «Código de acceso…». Se le entrega el código (vale 72 horas y
  un solo uso) y el socio activa su cuenta en `/mi/` con su número de carnet. El mismo código sirve para
  recuperar la contraseña.
- **Suspender o dar de baja**: desde la ficha. La baja pide escribir el número de carnet para confirmar.
- **Derechos de protección de datos**: la ficha permite «Descargar sus datos» (JSON) y «Anonimizar…» a
  petición. Anonimizar es irreversible y conserva los préstamos y pagos como «socio anónimo».

## 3. Mostrador

Todo empieza por el código escaneado. `F2` vuelve a la caja del código y `Esc` la limpia.

| Qué | Cómo |
|-----|------|
| Prestar | Escanea la copia y luego el carnet o el DNI |
| Devolver | Escanea la copia y pulsa «Devolver» (o «Devolver dañado») |
| Renovar | Escanea la copia o búscala en la ficha del socio |
| Cobrar una multa | «Cobrar» en el mostrador o en la ficha del socio; se genera el recibo |
| Entregar una copia apartada | Escanea la copia: aparece el socio que la espera |

- **Multas**: tarifa diaria según el tipo de obra, con tope en el valor de reposición de la copia. Una copia
  devuelta dañada se cobra por su valor de reposición.
- **Lista de espera**: cuando vuelve una copia con lista, se aparta para el primero. El socio tiene 3 días
  para aceptarla (con avisos el primer día, el segundo y el último) y, una vez aceptada, otros 3 para
  recogerla. Si no responde, pierde el turno y pasa al siguiente.
- **Sin conexión con el servidor**: el mostrador lo indica y sigue prestando y devolviendo. Lo apuntado se
  envía solo al volver la conexión, con su día real. Lo que el servidor rechace queda como conflicto para
  resolverlo a mano. No cierres la pestaña hasta que el contador «por enviar» llegue a cero.

## 4. Actividades

- **Actividades** → «Nueva actividad»: fecha, aforo, edades y categoría. «Duplicar…» copia una actividad para otra fecha.
- Los socios se apuntan desde el portal; si no hay plazas, entran en lista de espera y suben solos cuando
  alguien se da de baja.
- El día de la actividad, imprime la lista y marca «Vino» o «No vino». La asistencia suma puntos de fidelidad
  y permite valorar la actividad. Faltar no tiene sanción.
- Cancelar avisa a todos los apuntados con el motivo.

## 5. Informes y registro

- **Informes**: prestadas ahora, con retraso, cargos, cobrado y pendiente, préstamos abiertos y deudores.
- **Registro** (solo administradores): quién cambió qué y cuándo, incluidos los intentos de entrar. Se
  conserva 24 meses por defecto (se ajusta en **Privacidad**).

## 6. Mantenimiento

- **Copias de seguridad**: el servicio `copias` hace una copia diaria a las 03:00 y guarda 7 diarias, 4
  semanales y 6 mensuales. Comprueba de vez en cuando que se generan y guarda alguna fuera del servidor.
  Restaurar simula por defecto (ver [despliegue.md](despliegue.md#copias-de-seguridad)).
- **Actualizar** a una versión nueva: copia de seguridad, `git pull` y `docker compose up -d --build`. Las
  migraciones de la base de datos se aplican solas al arrancar (ver
  [despliegue.md](despliegue.md#actualizar)).
- **Contraseña olvidada del único administrador**: desde la consola del servidor,

  ```bash
  docker compose run --rm api python -m biblioteca.api restablecer-contrasena --email marta@biblioteca.es
  ```

## 7. Problemas frecuentes

| Síntoma | Causa y solución |
|---------|------------------|
| No llegan los emails | Avisos sin activar en **Mensajes**, o SMTP mal configurado: `docker compose run --rm avisos python -m biblioteca.avisos prueba --para tu@email.es` |
| El móvil no ofrece notificaciones | La web no va por HTTPS o el móvil no confía en el certificado (ver [despliegue.md](despliegue.md#https-en-la-red-de-la-biblioteca-perfil-https)) |
| `password authentication failed for user "biblioteca_app"` | El script de inicio de Postgres llegó con finales CRLF (ver [despliegue.md](despliegue.md)) |
| Un préstamo hecho sin conexión aparece como conflicto | El servidor lo rechazó (multa pendiente, copia ya prestada...): resuélvelo a mano y quítalo de la cola |

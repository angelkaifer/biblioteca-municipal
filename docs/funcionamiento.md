# Funcionamiento: modelo y reglas de negocio

Qué guarda el programa y qué reglas aplica en el mostrador, el portal y el quiosco.

## Modelo de datos

| Clase | Qué es | Datos principales |
|---|---|---|
| `Obra` (abstracta) | La obra, sin importar cuántas copias haya | título, subtítulo, año, idioma (ISO), contribuciones, editorial, materias |
| `Libro` / `Revista` / `Audiovisual` | Tipos de obra | ISBN, páginas, edición / ISSN, número, fecha / EAN, formato, duración, edad mínima |
| `Seccion` | Zona de la biblioteca (dato de cada biblioteca, no del código) | código del tejuelo (fijo), nombre, planta, lugar, orden, activa |
| `Ejemplar` | Una copia física | código de barras, obra, sección, signatura (ubicación = sección + signatura), estado físico, solo sala, alta, valor de reposición, baja |
| `Socio` | Persona con carnet | nombre, apellidos, DNI/NIE, nacimiento (→ edad y tipo), contacto, alta, caducidad, estado, multas |
| `Contacto` / `Direccion` | Objetos de valor | email, teléfono / vía, número, CP, municipio, provincia |
| `Prestamo` | Un ejemplar prestado a un socio | fechas, renovaciones, cargo, estado al devolver |
| `AvisoReserva` | Copia apartada para el primero de la cola | ejemplar, socio, fecha, fecha límite, motivo |
| `Pago` | Recibo de una multa | socio, importe, fecha, concepto |
| `Biblioteca` | Aplica las reglas sobre el almacén que recibe | nombre, municipio, dirección y unidad de trabajo |

Tarifas por tipo de obra: Libro 21 días y 0,50 €/día (reposición por defecto 20 €), Revista 7 días y 0,75 €/día (6 €),
Audiovisual 3 días y 1,00 €/día (15 €). Tipos de socio por edad: Infantil (<14) 3 préstamos, Adulto 5, Mayor (65+) 5.

## Reglas de negocio

- **Prestar** una copia: el ejemplar debe ser prestable (no de baja, no solo sala, no dañado), no estar prestado ni
  apartado; el socio no puede estar de baja ni suspendido, ni tener el carnet caducado ni multas, ni superar el límite
  de sus condiciones (tipo + nivel), ni tener ya otra copia de la misma obra, y debe tener la edad mínima del audiovisual.
- **Multa** = tarifa diaria del tipo × días de retraso, con **tope en el valor de reposición del ejemplar**.
  Si vuelve **dañado** se cobra su valor de reposición y la copia queda fuera de préstamo.
- **Renovar**: suma otro plazo al límite. Una vez, o más si su nivel lo da (hasta 5). No si está vencido, si alguien
  espera la obra o si el socio tiene algún impedimento.
- **Lista de espera por obra**: solo si no hay copias libres. La primera copia que quede libre (devuelta o nueva)
  se aparta para el primero de la cola con un `AvisoReserva`; **nunca se presta sola**. Tiene 3 días para aceptarla
  (contando el día en que le toca; desde Mi biblioteca o en el mostrador) y, tras aceptar, 3 más para recogerla. El
  préstamo empieza cuando el mostrador se la entrega. Si renuncia o deja pasar un plazo, pasa al siguiente. Los dos
  plazos son datos de la biblioteca (`PATCH /avisos/plazos`).
- **Plan de fidelidad**: todos los socios participan
  desde el alta, gratis y sin trámites. Puntuación = **antigüedad** (25 por año completo, hasta 20 años; nunca se
  pierde) + **uso** de los últimos 12 meses (10 por devolver a tiempo y sin cargo, 5 por recoger una reserva; como
  mucho 100 por semana). Niveles de fábrica: Lector 0, Lector habitual 150 (+1 préstamo, +1 renovación, +2 días para
  recoger), Gran lector 400 (+2/+2/+4) y Lector de honor 700 (+3/+2/+4); un sello cada 5 años. Los puntos se apuntan
  solos en la misma operación (nadie los apunta a mano); la puntuación se calcula, no se guarda. Los beneficios solo
  suman y quedan en pausa con multas, suspensión o carnet caducado. Todo es configurable (`PATCH /fidelidad`).
- **Actividades** (clubs de lectura, talleres, cuentacuentos...; categorías libres de cada biblioteca): gratis y sin
  prioridad para nadie. Con aforo, quien llega sin sitio entra en la **lista de espera** y, si alguien se da de baja
  (hasta que empieza) o se amplía el aforo, la plaza pasa al primero que esperaba. La inscripción se cierra N horas
  antes (2 por defecto). El personal marca la **asistencia** (también de quien viene sin apuntarse, si queda sitio):
  suma los puntos de la actividad (20 por defecto); desmarcarla apunta una **anulación** en negativo. Solo quien
  vino **valora** (1 a 5 estrellas y un comentario que solo lee el personal), hasta 30 días después: 5 puntos. La
  media se publica a partir de 3 valoraciones. No venir con plaza cuenta como **inasistencia**, sin sanción.
- **Temporadas** (ruta de retos trimestral): cada temporada tiene una o varias **rutas** por tramo de edad (el socio
  sigue la primera que encaje con su edad el primer día) con 1 a 12 **retos** de un catálogo cerrado que el programa
  comprueba solo: tema nuevo (no llevado el año anterior), tipo de obra, sección, obra anterior a un año, asistencias,
  valoraciones y devoluciones a tiempo (a cero si alguna llega tarde). El **recorrido** da premios al cumplir cierto
  número de retos (de fábrica: 1 sello «Primer paso», 2 cartón, 3 +20 puntos, 4 marcapáginas, 5 +30) y completar la
  ruta da el **sello de temporada** (se queda para siempre), el certificado imprimible y 50 puntos. Los puntos de la
  ruta no cuentan para el tope semanal. Se revisa al prestar, devolver, marcar asistencia y valorar; cada casilla se
  apunta una sola vez y lo ganado no se quita. El avance se calcula; solo se guardan sellos y puntos. Empezada una
  temporada, solo cambian el nombre y el fin.
- **Pagos**: `biblioteca.pagar_multa(socio, importe, fecha, concepto)` cobra y guarda el recibo.

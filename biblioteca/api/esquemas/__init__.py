"""Esquemas Pydantic: la forma del JSON que entra (…Crear, …Cambios) y sale (…Salida).

Nunca se devuelve un objeto del dominio tal cual: cada salida se construye con
``desde(...)``. Pydantic comprueba la forma (tipos, obligatorios, longitudes); las reglas
las comprueba el dominio al construir sus objetos.
"""

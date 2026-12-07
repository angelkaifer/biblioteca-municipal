"""Proceso de avisos: barre el estado, apunta los avisos y los entrega por email y push.

Corre en su propio contenedor (``python -m biblioteca.avisos trabajar``), separado de la API:
si el servidor de correo va lento, la web no lo nota.
"""

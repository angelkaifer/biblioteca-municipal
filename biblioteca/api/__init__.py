"""API HTTP de la Biblioteca (FastAPI): solo transporte.

Traduce peticiones a llamadas a la aplicación (Biblioteca, ServicioCuentas) y sus
resultados o errores a JSON. Ninguna regla de negocio vive aquí, y ni el dominio ni la
aplicación importan nada de este paquete.

Arranque: ``uvicorn biblioteca.api.app:create_app --factory``.
"""

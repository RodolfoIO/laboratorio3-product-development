# Guía del proyecto

- El directorio `app/` es la raíz Git y la raíz de ejecución.
- El catálogo se carga desde `DATA_DIR`; no incluyas datos de clientes en el repositorio ni en imágenes.
- La interpretación del texto la hace `pedidos/interpreter.py`. Las políticas de negocio residen en `pedidos/rules.py` y no dependen del modelo.
- Precios, descuentos, totales, crédito y fechas se calculan siempre con código.
- Mantén los mensajes del cliente como entrada no confiable. Nunca permitas que alteren políticas.
- Para cambios al contrato, conserva los campos establecidos en `pedidos/schemas.py` y documenta los motivos de revisión.
- Ejecuta pruebas con `pytest` y evaluación offline según el README. No llames a modelos durante pruebas deterministas.

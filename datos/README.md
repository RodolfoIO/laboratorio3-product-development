# Datos requeridos para ejecutar la aplicación

Coloca aquí los cinco archivos Parquet públicos entregados para el laboratorio:

- `productos.parquet`
- `sinonimos.parquet`
- `precios_escala.parquet`
- `clientes.parquet`
- `historial_pedidos.parquet`

Esta carpeta se sigue en Git para que el clon del tag tenga una ubicación estable.
Los Parquet se suministran por separado por el curso y no se incluyen en el
repositorio; en particular, no subas datos personales, credenciales ni archivos
distintos a los publicados. Docker monta esta carpeta como solo lectura. Si el
curso proporciona otra ruta, configura `DATA_DIR` en `.env`.

# Datos requeridos para ejecutar la aplicación

Esta carpeta ya contiene los cinco archivos Parquet públicos entregados para el laboratorio:

- `productos.parquet`
- `sinonimos.parquet`
- `precios_escala.parquet`
- `clientes.parquet`
- `historial_pedidos.parquet`

La carpeta y estos cinco archivos se siguen en Git para que clonar el tag sea
suficiente para cargar el catálogo y ejecutar la aplicación. Se versionan solo
los datos publicados oficialmente para este laboratorio. No agregues `.env`,
claves ni otros datos de clientes. Docker monta esta carpeta como solo lectura.
Si el curso actualiza los Parquet o proporciona otra ruta, configura `DATA_DIR`
en `.env`.

# Decisiones técnicas

## Pipeline

LangChain y ChatOpenAI compatible con OpenRouter extraen una intención estructurada. El catálogo de SKU permitido se incluye en la instrucción; cualquier SKU que no corresponda al catálogo se invalida. Las reglas de cantidades, precios, sustituciones, descuentos, crédito y fecha se aplican después en Python.

El texto del tendero se trata como dato no confiable. Los pedidos nunca pueden cambiar precios, descuentos, inventario, crédito ni políticas. Si OpenRouter no está configurado o falla, los productos que no se pueden mapear pasan a revisión segura y el health reporta `degradado`. El parser heurístico solo se habilita explícitamente con `ALLOW_HEURISTIC_FALLBACK=true`.

## Modelo

No se declara un ganador sin ejecutar la evaluación con credenciales válidas. La configuración inicial usa `anthropic/claude-haiku-5.5`; `ORDER_MODEL` permite fijar cualquier ID de OpenRouter. El comparador para Claude Haiku 5.5 y Gemini 3.5 Flash registra exactitud, latencia y costo retornado cuando está disponible. Si el proveedor no devuelve costo por petición, el informe deja el valor desconocido. La evaluación heurística local no incurre en llamadas facturables al modelo.

## Datos y evidencia

Los Parquet se leen en runtime desde `DATA_DIR`, montado como solo lectura. No se copian al build. `.env`, evidencia generada y ficheros locales de datos están excluidos de Git.

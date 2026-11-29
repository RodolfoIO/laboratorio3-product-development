# Decisiones del Laboratorio 3

## Selección provisional del modelo

Fecha de evaluación: 2026-11-28. Se usaron los 84 casos de `../lab3/ejemplos/mensajes_dev.jsonl` mediante OpenRouter, con el mismo catálogo y las mismas reglas deterministas.

| Modelo | Aciertos exactos | Exactitud | Latencia media | Costo reportado |
| --- | ---: | ---: | ---: | ---: |
| `anthropic/claude-haiku-5.5` | 23/84 | 27.38% | 2,855 ms | USD 0.106 (USD 0.00126/caso) |
| `google/gemini-3.5-flash` | 26/84 | 30.95% | 5,297 ms | USD 1.46 (USD 0.01738/caso) |

Se selecciona Gemini de forma provisional porque el criterio del plan prioriza exactitud: obtuvo tres coincidencias exactas más. Claude fue unos 2.44 s más rápido por caso. Ambos resultados son bajos y la diferencia de exactitud es pequeña; hay que revisar los errores antes de usar cualquiera para confirmar pedidos automáticamente.

OpenRouter no devolvió costo por respuesta ni conteo de tokens en los resultados. Se incorporaron los costos totales del benchmark que el usuario reportó desde OpenRouter: USD 0.106 para Claude y USD 1.46 para Gemini. Gemini costó 13.8 veces más y tardó 2.44 s más por caso, a cambio de tres aciertos exactos adicionales. Como referencia consultada el día de la evaluación, OpenRouter publica para Claude Haiku 5.5 tarifas base de USD 0.10/M tokens de entrada y USD 0.50/M de salida ([ficha de Claude Haiku 5.5](https://openrouter.ai/anthropic/claude-haiku-5.5/)); para Gemini 3.5 Flash publica USD 1.50/M de entrada y USD 9.00/M de salida ([ficha de Gemini 3.5 Flash](https://openrouter.ai/google/gemini-3.5-flash)). Los importes observados prevalecen sobre estas tarifas de referencia.

Resultados detallados por caso (versionados en Git):

- `evidencia/comparacion_anthropic_claude_haiku_5_5.json`
- `evidencia/comparacion_google_gemini_3_5_flash.json`

## Casos propios y trazas

`evaluacion/casos_propios.jsonl` agrega seis regresiones de alias/cantidad, sustitución, mensajes múltiples con corrección, exclusión y mensajes fuera de alcance. En ejecución determinista local obtuvo 6/6 coincidencias exactas. Este resultado verifica las reglas cubiertas por esos casos y no representa el benchmark general.

Las evaluaciones producen un run y una traza MLflow por caso en `lab3-pedidos-evaluacion`. El experimento local utilizado tiene ID `2`; el run final de seis casos es `f49088511af546dd9131084ce1532719`. Los IDs de las seis trazas se incluyen en `evidencia/evaluacion_casos_propios.json`; `evidencia/trazas_mlflow.json` guarda el ID del experimento/run, las métricas y una traza leída de vuelta con su span. Las trazas omiten mensajes libres e identificadores de cliente.

La captura real de la lista de trazas está versionada en `evidencia/trazas_mlflow.png`. Se ven trazas de ambos runs de los casos propios (12 filas en total); `evidencia/trazas_mlflow.json` registra los datos del run final de seis casos. La captura de la vista de evaluación/runs sigue pendiente: Edge headless no generó un archivo válido para esa vista y no se incluye una imagen simulada.

## Decisiones de operación

- Los cinco Parquet publicados por el curso se versionan en `datos/` para que el tag se pueda clonar y arrancar sin preparar una carpeta hermana. No se incluyen credenciales ni datos locales ajenos al paquete publicado.
- El catálogo se carga desde `DATA_DIR`; el volumen Compose se monta como solo lectura.
- La API y el evaluador cargan `.env` automáticamente cuando se ejecutan localmente.
- Compose configura MLflow para aceptar los hosts internos/locales necesarios y servir artefactos a clientes remotos desde el volumen persistente.
- `pedidos/tracing.py` envuelve los spans de forma best-effort: fallos de tracking no detienen la API y la telemetría no almacena texto de mensajes.
- `ALLOW_HEURISTIC_FALLBACK=false` mantiene revisión segura si la interpretación remota falla.

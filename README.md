# Laboratorio 3: API de toma de pedidos

API FastAPI para interpretar mensajes de tenderos. La extracción estructurada usa LangChain y OpenRouter cuando hay credenciales; sin modelo disponible, los pedidos inciertos pasan a revisión segura. El parser heurístico local se puede habilitar explícitamente. Las decisiones comerciales siempre se calculan con código determinista.

## Requisitos

- Docker Desktop con el motor Linux activo, o Python 3.11–3.14.
- Los cinco Parquet publicados por el curso, colocados en `datos/` (o una ruta indicada por `DATA_DIR`).
- `OPENROUTER_API_KEY` para usar los modelos. No guardes esta clave en el repositorio.

## Inicio con Docker Compose

Desde `Laboratorio 3/app`:

```powershell
Copy-Item .env.example .env
# Edita .env y establece OPENROUTER_API_KEY
docker compose up --build
```

Los cinco Parquet publicados por el curso ya están en `datos/`; no se requiere copiarlos para un clon del repositorio. Consulta [datos/README.md](datos/README.md). La ruta predeterminada monta `./datos` en `/data` como solo lectura. Para otra ubicación, configura `DATA_DIR` en `.env`; esa ruta debe existir en el host. La API escucha en `http://localhost:8000`, MLflow en `http://localhost:5000`. MLflow persiste en un volumen Docker. Si MLflow se cae, los pedidos siguen procesándose, el tracking se omite temporalmente tras un intento acotado a 2 s y `/health` informa `degradado`.

Sin Docker (Python 3.11–3.14):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn pedidos.api:app --reload --port 8000
```

La API y el evaluador cargan `.env` automáticamente desde `app/`. Ajusta allí `DATA_DIR`, `OPENROUTER_API_KEY` y las opciones de MLflow; no pegues secretos en los comandos ni los agregues a Git. En Docker Compose, la API usa el nombre interno `mlflow`; en ejecución local el evaluador usa `http://localhost:5000`. Si no hay clave, las solicitudes que requieren interpretación quedan en revisión segura, salvo que habilites explícitamente `ALLOW_HEURISTIC_FALLBACK=true`.

## API

`GET /health` informa disponibilidad del catálogo, interpretación y MLflow. `POST /v1/pedidos/interpretar` recibe:

```json
{
  "cliente_id": "C029",
  "fecha_hora": "2026-11-28T14:53:00",
  "mensajes": ["72 botellas de agua pura cristal 600 ml y 3 de jugo huerto naranja"]
}
```

La respuesta contiene `estado`, `lineas`, `total`, `fecha_entrega`, `sustituciones`, `pendientes`, `motivos_revision` y `confirmacion`. Cliente inexistente devuelve 404; solicitud mal formada devuelve 422. Fecha con hora local, sin zona indicada, sigue el calendario de la ruta.

## Datos y políticas

Se requieren `productos.parquet`, `sinonimos.parquet`, `precios_escala.parquet`, `clientes.parquet` e `historial_pedidos.parquet`. La carga valida que estén presentes y no modifica los ficheros. El path configurable `DATA_DIR` apunta por defecto a `./datos`, carpeta incluida en el clon mediante un README de instrucciones. Copia ahí únicamente los Parquet publicados por el curso; no incluyas archivos locales de clientes ni credenciales en Git o en la imagen. El volumen en Compose es de solo lectura.

La política se implementa en `pedidos/rules.py`: conversión exacta de unidades, correcciones, exclusiones, historial de pedidos entregados, sustitutos disponibles, escalas de descuento, límite de crédito, corte a las 14:00 y próxima visita. Los casos ambiguos, artículos fuera de catálogo y cantidades no convertibles quedan pendientes. La aplicación usa esas reglas localmente y no necesita un archivo `politicas.md` externo para arrancar.

## Pruebas y evaluación

```powershell
pip install -e ".[dev]"
pytest
python -m evaluacion.run evaluacion/casos_propios.jsonl --output evidencia/evaluacion_casos_propios.json
```

La suite determinista no necesita internet ni credenciales. La evaluación local informa exactitud exacta y latencia, escribe el resultado y lo registra en MLflow si está disponible. Para comparar los dos modelos, coloca `mensajes_dev.jsonl` publicado por el curso en `evaluacion/` y usa una clave válida:

```powershell
python -m evaluacion.run evaluacion/mensajes_dev.jsonl --compare --output evidencia/comparacion.json
```

`evaluacion/casos_propios.jsonl` contiene los casos propios en el mismo esquema que `mensajes_dev.jsonl`. Los resultados JSON y las capturas PNG/JPG de MLflow en `evidencia/` sí se incluyen en Git. También se versionan únicamente los Parquet públicos publicados por el curso; no agregues `.env`, claves ni otros datos de clientes.

La evaluación registra un run en el experimento `lab3-pedidos-evaluacion` y una traza por caso. Las trazas guardan ID del caso, número y longitud de mensajes, modelo, SKU/cantidad y resultado de reglas; omiten identificador de cliente y texto libre. La API registra spans anidados de extracción y aplicación de políticas en `MLFLOW_EXPERIMENT_NAME`. `MLFLOW_HTTP_REQUEST_TIMEOUT` limita llamadas al tracking (2 s en Compose); después de un fallo se omiten nuevos intentos durante cinco segundos. Si MLflow no está configurado o falla, la API sigue operativa.

El flag `--llm` invoca `ORDER_MODEL` e informa exactitud, latencia y costo cuando el proveedor lo devuelve. `--compare` evalúa Claude Haiku 5.5 y Gemini 3.5 Flash, guardando resultados separados con fecha, ID de modelo y configuración. Si OpenRouter no devuelve costos por petición, documenta el costo total reportado por el proveedor y la tarifa de referencia. Compara primero exactitud; en empate, latencia y luego costo.

## Limitaciones de los datos entregados

Los nombres de columnas Parquet pueden variar y el cargador acepta alias comunes en español. Si un esquema usa otro nombre, añade explícitamente ese alias al cargador. Para validar la integración local, ejecuta el API con los archivos entregados y revisa el log de carga. La operación debe detenerse si falta un archivo esencial.

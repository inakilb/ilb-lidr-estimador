# Entrega de la sesión 4: del chat a la interfaz de producto

Rama: [`feature/sesion-04`](https://github.com/inakilb/ilb-lidr-estimador/tree/feature/sesion-04). El enunciado la llama `pre-session-04`; uso el mismo formato que en las entregas anteriores (`feature/sesion-02`, `feature/sesion-03`).

Este documento resume la entrega del ejercicio previo a la sesión 4: qué pide cada parte del enunciado y dónde está, cómo se levanta, cómo se ejecutan los tests, en qué me he desviado del enunciado (y por qué) y qué he añadido a la interfaz para poder comparar. El detalle completo está en el [README](README.md).

## Capturas

![Formulario y panel lateral con las métricas y las opciones](screenshots/screenshot_1.png)

**Formulario** (centro, lo que pide el enunciado). La descripción y los tres parámetros tipados, más dos añadidos:

- **Versión del prompt** (`v1`, `v2` o `v3`): elige con qué plantilla se construye el prompt, para comparar versiones con la misma descripción.
- **Estimar** envía la petición; la estimación aparece debajo según el modelo la escribe (_streaming_), con el texto enviado y sus parámetros.
- **Ver prompt** no llama al LLM: muestra en el panel lateral el system prompt que recibiría el modelo con los parámetros elegidos.

**Panel lateral, arriba:**

- **Última estimación**: proveedor, modelo y opciones usadas; tokens de entrada (con su desglose de caché del proveedor) y de salida; tiempo de respuesta y hasta el primer fragmento; coste en USD; estado de la caché de respuestas; y la nota de la evaluación automática con las comprobaciones que fallan.
- **Opciones** de la siguiente estimación: **proveedor** y **modelo** (los que tienen API key en la API), el orden de **respaldo** si el proveedor falla, y los interruptores **Usar los ejemplos (CAG)**, **Evaluar la estimación** y **Usar caché**.
- **Sesión**: **Descargar comparativa** genera un informe HTML con todas las estimaciones de la sesión (una tabla resumen y cada estimación completa); **Limpiar historial** vacía la sesión.

![Estimación, prompt del sistema y ejemplos CAG elegidos](screenshots/screenshot_2.png)

**Panel lateral, abajo:**

- **System prompt**: el prompt exacto que genera la API para el último envío (con su longitud) y, debajo, para qué parámetros y versión es.
- **Contexto CAG**: los ejemplos que lleva ese prompt. Con `v3` son solo los 3 del tipo de proyecto (aquí, «Web corporativa»).

Cada estimación tiene además su botón **Descargar informe**: un HTML con las opciones, las métricas, la estimación y la descripción enviada. Los informes se generan en el navegador; no se guarda nada en el servidor.

En la captura se ve también para qué sirve la evaluación: la estimación sacó un 0,80 porque el modelo escribió «Contingency» y la nota del IVA en inglés.

## Cómo se levanta

```bash
uv sync                                  # dependencias (o: pip install -r requirements.txt)
cp .env.example .env                     # y rellenar ANTHROPIC_API_KEY
uv run uvicorn app.main:app --reload     # API: http://localhost:8000 (Swagger en /docs)
uv run streamlit run streamlit_app.py    # en otra terminal, el formulario: http://localhost:8501
```

Opcional: `docker compose up -d redis` y `REDIS_URL=redis://localhost:6379` en el `.env` para la caché de respuestas, o `docker compose up --build` para levantar la API y Redis en Docker.

Una estimación desde la terminal, con uno de los ficheros de ejemplo:

```bash
curl -s -X POST http://localhost:8000/api/v1/estimate \
  -H "Content-Type: application/json" -d @transcripciones/tienda-vinos.json
# otra versión del prompt:
curl -s -X POST "http://localhost:8000/api/v1/estimate?prompt_version=v2" \
  -H "Content-Type: application/json" -d @transcripciones/tienda-vinos.json
```

## Cómo se ejecutan los tests

```bash
uv run pytest                                  # 879 tests, unos 30 s, sin LLM ni API keys
uv run pytest tests/test_prompts.py            # solo los tests de las plantillas (milisegundos)
uv run ruff check . && uv run ruff format --check .
```

Los tests no llaman a ningún proveedor y no leen el `.env`. La CI de GitHub Actions ejecuta lo mismo en cada push, más un arranque real del servicio.

## Qué pide el enunciado y dónde está

| Parte                                  | Qué hay                                                                                                                                                                                                                                                                                                                       |
| -------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1. Schemas                             | `app/schemas/parameters.py`: `ProjectType`, `DetailLevel`, `OutputFormat`. `app/schemas/estimation.py`: `EstimationRequest` con `description` y los tres parámetros obligatorios; `EstimationResponse` con `prompt_version` y los parámetros usados                                                                           |
| 1. Formulario                          | `streamlit_app.py`: `st.form` con la descripción, los tres selectores (con nombres en español), la versión del prompt y los botones «Estimar» y «Ver prompt». El cliente solo habla con la API (`api_client.py`)                                                                                                              |
| 2. Plantillas y loader                 | `app/prompts/estimation/v1/`, `v2/` y `v3/` con `system.j2`, `user.j2` y `examples.j2`; `app/prompts/loader.py` con `render_estimation_prompt(request, version) -> (system, user)`, `StrictUndefined`, `trim_blocks` y `lstrip_blocks`. Los bloques condicionales de `output_format` y `detail_level` están en `v2/system.j2` |
| 3. Endpoint                            | `POST /api/v1/estimate` (y `POST /api/v1/estimate/stream`, por SSE) reciben un `EstimationRequest`, generan el prompt con el loader y lo envían como mensajes `system` y `user` separados                                                                                                                                     |
| 4. Tests del template                  | `tests/test_prompts.py`: `test_v2_description_inside_its_block`, `test_v2_format_keyword_only_when_requested`, `test_v2_assumptions_per_phase_only_when_detailed`, y además instantáneas de `v1`, render determinista de las 108 variantes y versiones desconocidas                                                           |
| Bonus: versionado real                 | `?prompt_version=v1\|v2\|v3` en los dos endpoints y en `GET /api/v1/context`; `GET /api/v1/config` lista las versiones; selector en el formulario. Una versión desconocida da 422                                                                                                                                             |
| Bonus: proyectos similares             | Resuelto en el servidor en lugar de en la petición: `v3` (por defecto) incluye solo los ejemplos del tipo de proyecto pedido, 3 por tipo (18 en total)                                                                                                                                                                        |
| Bonus: registro del prompt renderizado | Evento `prompt_rendered` (structlog) con la versión, la plantilla, un hash SHA-256 y la longitud, nunca el texto; cada estimación lleva `system_prompt_sha256` y `example_count` en sus logs                                                                                                                                  |

## Las tres versiones del prompt

| Versión        | Qué hace                                                                                                                                              |
| -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `v1`           | El prompt de la sesión 3, sacado del código byte a byte (los tests lo comparan con una instantánea). No usa los parámetros                            |
| `v2`           | Sigue los tres parámetros: tipo de proyecto en el rol, bloque `<output_format>` y bloque `<detail_level>`, con los 7 ejemplos                         |
| `v3` (defecto) | Las instrucciones de `v2`, pero solo con los 3 ejemplos del tipo de proyecto de la petición: un filtro por metadatos, como la primera etapa de un RAG |

En una prueba real con la misma transcripción y los mismos parámetros, `v3` envió unos 3.800 tokens de entrada frente a unos 7.200 de `v2` (cerca de la mitad), con el mismo formato de salida, y la primera llamada costó un tercio menos (0,0105 $ frente a 0,0160 $ con `claude-haiku-4-5`). Hay un matiz que vi gracias a las métricas: el prompt de `v3` queda por debajo del mínimo que Anthropic guarda en caché, así que en llamadas repetidas en 5 minutos `v2` (que lee su prompt de caché al 10 % del precio) sale algo más barata.

## Desviaciones del enunciado

- **Longitud de `description`: de 50 a 50.000 caracteres**, no de 20 a 2.000. Las transcripciones reales de reuniones superan con mucho los 2.000 caracteres (la más larga de `transcripciones/` tiene unos 33.000).
- **La respuesta mantiene `estimation`** (el nombre de las sesiones 2 y 3) en lugar de `text`, y añade `prompt_version`, los parámetros, el modelo, los tokens, el coste y la evaluación automática.
- **`v1` no tiene los bloques condicionales.** La dejé como el prompt anterior byte a byte, para demostrar que el paso a plantillas no cambió nada (ni las claves de la caché). Los parámetros entran en `v2`, siguiendo la regla de que una versión no se edita: se crea otra.
- **Los ejemplos son los de la sesión 2**, llevados a `examples.j2` y no inventados de nuevo. `v3` añade 11 ejemplos ficticios para tener 3 por tipo; los tests comprueban sus cuentas igual que las de los originales.
- **Dos tipos de proyecto más:** `website` y `ecommerce`, porque son los proyectos de los ejemplos y de las transcripciones de prueba.
- **La estimación se escribe en español**, como en las sesiones anteriores. Las instrucciones de las plantillas están en inglés.
- **La evaluación automática** (reglas sobre la tabla de la estimación) solo se aplica al formato `phases_table` con detalle `medium` o `detailed`, que son los que tienen esa tabla.
- **El formulario conserva lo de la sesión 3:** la respuesta en _streaming_, el historial de estimaciones, el panel con el contexto CAG, las métricas y los informes HTML. Las opciones técnicas (proveedor, modelo, caché, evaluación) siguen en el panel lateral.

## Extra: un banco de pruebas para entender el sistema

El enunciado pide un formulario que envíe una petición tipada. El mío hace eso, pero además he añadido el panel lateral, la versión del prompt en el formulario, los informes y la comparativa. Lo he hecho porque no quiero solo un estimador que funcione: quiero entender **por qué** da cada resultado, para poder refinarlo. Para eso necesito una forma sencilla de cambiar una sola cosa y comparar lo que pasa:

- **Proveedores y modelos.** La misma descripción con Anthropic, OpenAI o Gemini, y con modelos baratos o de gama alta, para comparar calidad, coste y tiempo.
- **Versiones del prompt.** `v1`, `v2` y `v3` con los mismos parámetros, para ver qué aporta cada cambio de plantilla (por ejemplo, que `v3` reduce a la mitad los tokens de entrada).
- **Con o sin ejemplos.** Cuánto pesa el contexto CAG en la calidad y en el coste.
- **Caché.** Con la caché de respuestas, una petición repetida cuesta 0 y tarda milisegundos; sin ella, se ve el coste real y la caché del prompt del proveedor (los tokens escritos y leídos de caché).
- **Evaluación automática.** Una nota de 0 a 1 con las reglas que se incumplen (sumas, contingencia, IVA, duración…), sin llamar a otro LLM, para comparar con un número y no solo a ojo.
- **System prompt y ejemplos a la vista.** Lo que recibe el modelo, exactamente, sin leer el código.
- **Informes y comparativa.** Guardan cada prueba con sus opciones y métricas. En la comparativa, las estimaciones de un mismo texto llevan la misma etiqueta (T1, T2…), así que se comparan las filas que solo cambian en una opción.

Todo esto usa la API como cualquier otro cliente (`GET /api/v1/config`, `GET /api/v1/context` y `POST /api/v1/estimate/stream`): el formulario no tiene API keys ni lógica de negocio, y lo mismo se puede hacer con `curl`.

## Fuera de esta entrega

Como pide el enunciado, no adelanto el temario del directo: salida estructurada, guardrails y caché semántica. La caché de respuestas por coincidencia exacta (Redis) ya existía desde la sesión 3.

## Cómo se hizo

Cada paso es un cambio de [OpenSpec](https://github.com/Fission-AI/OpenSpec) con su propuesta, diseño, especificación y tareas (`openspec/changes/archive/`), y dos commits: la propuesta y la implementación.

1. `extract-service-models`: las clases de datos salen de los servicios a `app/schemas/`.
2. `add-prompt-templates`: el prompt pasa a plantillas Jinja2 (`v1`), sin cambiar ni un byte.
3. `add-typed-estimation-request`: petición tipada, `v2` con los parámetros y tests del template.
4. `chat-to-estimation-form`: el chat pasa a formulario.
5. `add-prompt-versioning`: `v3`, `?prompt_version=` y registro del prompt renderizado.

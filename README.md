# ilb-lidr-estimador

[![CI](https://github.com/inakilb/ilb-lidr-estimador/actions/workflows/ci.yml/badge.svg)](https://github.com/inakilb/ilb-lidr-estimador/actions/workflows/ci.yml)

Estimador de proyectos de software con arquitectura **CAG** (Cache-Augmented Generation). Proyecto 1 del curso LIDR, sesiones 2, 3 y 4.

> **Entrega de la sesión 4:** el resumen para la revisión (qué pide el enunciado y dónde está, cómo se levanta, tests, capturas, desviaciones y extras) está en [README_SESSION4.md](README_SESSION4.md).

Es un servicio FastAPI que recibe la transcripción de una reunión con un cliente y devuelve una estimación de software generada por un LLM. Usa como referencia unos ejemplos de estimaciones previas que se inyectan directamente en el prompt. Desde la sesión 3 también tiene una [interfaz de chat con Streamlit](#interfaz-de-chat-streamlit), para pegar la transcripción y leer la estimación sin usar curl ni Swagger. Desde la sesión 4, el usuario no escribe el prompt: elige el tipo de proyecto, el nivel de detalle y el formato de salida, y el servicio compone el prompt con esos [parámetros](#parámetros-y-opciones-de-la-petición) a partir de [plantillas versionadas](#plantillas-de-prompt).

```text
descripción (transcripción) + parámetros → plantilla del prompt + ejemplos → LLM → estimación en JSON
```

## Stack

- Python 3.11, gestionado con [uv](https://docs.astral.sh/uv/)
- FastAPI + Uvicorn
- Streamlit para la interfaz de chat
- pydantic-settings + python-dotenv para la configuración
- structlog para los logs estructurados (JSON en producción)
- [sse-starlette](https://github.com/sysid/sse-starlette) para la estimación en _streaming_ (Server-Sent Events)
- LLM: tres proveedores, Anthropic (`claude-haiku-4-5`, por defecto), OpenAI (`gpt-4o-mini`) y Gemini (`gemini-3.5-flash-lite`), cada uno con modelos económicos, intermedios y de gama alta: ver [Proveedores y modelos](#proveedores-y-modelos)
- [LiteLLM](https://docs.litellm.ai/) como única vía de llamada a los proveedores (el servicio no usa directamente sus SDK), fijado a una versión exacta: ver [Dependencias y cadena de suministro](#dependencias-y-cadena-de-suministro)

## Estructura

```text
app/
├── __init__.py
├── main.py              # App FastAPI, GET /health, router con prefijo /api/v1
├── config.py            # Configuración cargada desde .env
├── model_catalog.py     # Catálogo de modelos LLM: proveedor, precios y opciones por modelo
├── logging_config.py    # Logs estructurados (structlog): JSON o consola según APP_ENV
├── middleware.py        # X-Request-ID por petición y registro de errores inesperados
├── cors.py              # CORS configurable con CORS_ALLOWED_ORIGINS (desactivado por defecto)
├── report.py            # Informes HTML de la interfaz de chat (solo los usa Streamlit)
├── routers/
│   ├── __init__.py
│   ├── estimations.py   # POST /api/v1/estimate y POST /api/v1/estimate/stream (SSE)
│   └── config.py        # GET /api/v1/config y GET /api/v1/context
├── schemas/
│   ├── __init__.py
│   ├── estimation.py    # Modelos Pydantic de la petición, la respuesta y los eventos SSE
│   ├── limits.py        # Límites de longitud de la transcripción (los usa también el chat)
│   ├── config.py        # Modelos de /api/v1/config y /api/v1/context
│   ├── parameters.py    # Parámetros del prompt: tipo de proyecto, nivel de detalle, formato
│   ├── results.py       # Datos de una estimación (resultado, evaluación, respaldo, caché)
│   ├── providers.py     # Datos de las llamadas a los proveedores
│   └── prompts.py       # Un ejemplo CAG leído de las plantillas
├── services/
│   ├── __init__.py
│   ├── llm_service.py   # Llamada al LLM (el prompt sale de las plantillas)
│   └── cache.py         # Caché de respuestas en Redis (opcional, REDIS_URL)
└── prompts/
    ├── __init__.py
    ├── loader.py        # Renderiza las plantillas Jinja2 y lee los ejemplos
    └── estimation/
        ├── v1/          # Versión 1 del prompt (la de antes de los parámetros)
        │   ├── system.j2    # Rol, reglas, formato de salida y tratamiento de la transcripción
        │   ├── examples.j2  # Los 7 ejemplos de estimaciones previas (few-shot)
        │   └── user.j2      # Bloque que envuelve la transcripción
        ├── v2/          # Versión 2: sigue los parámetros de la petición
        │   ├── system.j2    # Rol con el tipo de proyecto, bloques de formato y de nivel de detalle
        │   ├── examples.j2  # Sus ejemplos (los mismos que en v1)
        │   └── user.j2      # Bloque <project_description> con la descripción
        └── v3/          # Versión 3, la que se usa: como v2, con los ejemplos del tipo de proyecto
            ├── system.j2    # Instrucciones de v2; pinta los ejemplos elegidos con un for
            ├── examples.j2  # 18 ejemplos con su project_type (3 por tipo)
            └── user.j2      # Como en v2
streamlit_app.py         # Interfaz de chat (Streamlit), cliente de la API: streamlit run streamlit_app.py
api_client.py            # Cliente HTTP de la API para el chat (configuración, contexto y streaming SSE)
.streamlit/config.toml   # Configuración de Streamlit (sin secretos)
transcripciones/         # Peticiones de ejemplo ({"description": ..., parámetros}) para probar el endpoint
tests/                   # Tests automáticos (pytest), sin llamadas al LLM
scripts/                 # check_live_estimation.py: comprobación de la prueba en vivo de CI
.github/workflows/ci.yml # Pipeline de CI (GitHub Actions)
Dockerfile               # Imagen del servicio (build multietapa con uv)
docker-compose.yml       # Arranque con Docker para desarrollo
.dockerignore            # Qué no entra en la imagen (incluido .env)
openspec/                # Especificaciones y cambios (desarrollo con OpenSpec)
.env.example             # Variables de entorno necesarias (sin valores)
pyproject.toml / uv.lock # Dependencias (requirements.txt se genera desde el lock)
```

## Puesta en marcha

```bash
# 1. Instalar dependencias
uv sync                            # o bien: pip install -r requirements.txt

# 2. Configurar variables de entorno
cp .env.example .env               # y rellenar ANTHROPIC_API_KEY

# 3. Arrancar el servidor
uv run uvicorn app.main:app --reload

# 4. (Opcional) En otra terminal, la interfaz de chat, que usa la API
uv run streamlit run streamlit_app.py
```

Ejecuta los comandos desde la raíz del repositorio para que se lea el `.env`. Si cambias el `.env`, reinicia el servidor: `--reload` solo detecta cambios en el código.

Con el servidor arrancado:

| URL                            | Qué hay                                                                                 |
| ------------------------------ | --------------------------------------------------------------------------------------- |
| <http://localhost:8000/docs>   | Documentación interactiva (Swagger UI), desde donde también se puede probar el endpoint |
| <http://localhost:8000/redoc>  | La misma documentación en formato ReDoc                                                 |
| <http://localhost:8000/health> | Estado del servicio                                                                     |
| <http://localhost:8000/>       | Redirige a `/docs`                                                                      |

`GET /health` no llama al LLM: solo indica si el servicio está levantado, si su configuración es válida y el estado de la [caché de respuestas](#caché-de-respuestas).

```json
{
  "status": "ok",
  "version": "0.1.0",
  "environment": "development",
  "llm": {
    "provider": "anthropic",
    "model": "claude-haiku-4-5",
    "fallbacks": []
  },
  "cache": "disabled"
}
```

`llm.fallbacks` es la lista de [proveedores de respaldo](#proveedores-de-respaldo) del proveedor configurado, en orden (por ejemplo `[{"provider": "openai", "model": "gpt-4o-mini"}]`), o `[]` si no hay. `cache` vale `ok` (Redis responde), `unavailable` (está configurada pero no responde, o rechaza las credenciales) o `disabled` (`REDIS_URL` vacía). Una caché caída no cambia `status`: las estimaciones siguen funcionando sin ella.

Siempre responde 200. Si la configuración no es válida (por ejemplo, falta la API key), devuelve `"status": "degraded"`, `"llm": null` y un `detail` con el problema. Por eso un monitor o la pipeline de CI deben comprobar el campo `status`, no solo el código HTTP. Los logs de la aplicación usan el nivel de `LOG_LEVEL`.

## Interfaz de chat (Streamlit)

```bash
uv run uvicorn app.main:app --reload    # primero, la API: http://localhost:8000
uv run streamlit run streamlit_app.py   # después, en otra terminal, el chat: http://localhost:8501
```

Desde la sesión 4 no es un chat de texto libre, sino un **formulario** (`st.form`), como pide el enunciado: el usuario no escribe el prompt, elige sus parámetros.

| Campo                    | Qué es                                                                                                        |
| ------------------------ | ------------------------------------------------------------------------------------------------------------- |
| Descripción del proyecto | La transcripción de la reunión (o un resumen). Se envía como `description`                                    |
| Tipo de proyecto         | App móvil, SaaS web, Herramienta interna, Pipeline de datos, Web corporativa o Tienda online (`project_type`) |
| Nivel de detalle         | Resumen, Intermedio o Detallado (`detail_level`)                                                              |
| Formato de salida        | Tabla de tareas por fases, Lista de partidas o Narrativo (`output_format`)                                    |
| Versión del prompt       | `v1`, `v2` o `v3` (por defecto); se envía como `?prompt_version=`                                             |
| **Estimar**              | Envía la estimación                                                                                           |
| **Ver prompt**           | No estima: actualiza el system prompt del panel lateral para los parámetros elegidos                          |

- **Los valores se quedan en el formulario** después de enviarlo, así que se puede volver a estimar la misma descripción con otros parámetros. La comparativa la etiqueta con la misma `T1`.
- **Ver prompt.** Dentro de un formulario, cambiar un selector no vuelve a ejecutar la app hasta que se envía. Por eso el system prompt del panel es el de la última vez que se pulsó «Estimar» o «Ver prompt» (al principio, el de los valores por defecto), y un texto debajo indica para qué parámetros es. La opción de los ejemplos está fuera del formulario y el prompt la sigue al momento.
- **Resultados, del más reciente al más antiguo**, debajo del formulario: cada uno con el texto enviado y sus parámetros, y la estimación con sus métricas, sus avisos de caché o respaldo y su informe para descargar.

El chat es un cliente más de la API (`api_client.py`): envía cada transcripción a [`POST /api/v1/estimate/stream`](#estimación-en-streaming-sse) y toma las opciones y el contexto del panel lateral de [`GET /api/v1/config` y `GET /api/v1/context`](#configuración-y-contexto-para-otros-clientes). No importa el servicio ni lee las API keys: solo lee `ESTIMATOR_API_BASE_URL` (por defecto `http://localhost:8000`), `APP_ENV` y `LOG_LEVEL`, del `.env` o del entorno. Las claves solo las tiene el proceso de la API. Streamlit, `markdown` (para los informes HTML) y `httpx` (el cliente HTTP) están en el grupo de dependencias `ui`, que `uv sync` instala por defecto y que también está en `requirements.txt`.

- **Un envío, una estimación, en _streaming_.** Cada vez que pulsas «Estimar» se pide una estimación, que aparece en pantalla según el modelo la escribe (`st.write_stream` sobre los eventos `token`). El modelo no ve las estimaciones anteriores. El historial solo se mantiene en pantalla mientras dure la sesión del navegador; al recargar la página empieza vacío.
- **Validación.** La hace la API: entre 50 y 50.000 caracteres, sin contar los espacios del principio y del final. El formulario envía el texto tal cual (como `description`, con los tres parámetros elegidos) y, si la API lo rechaza (422), muestra el límite como aviso. No se llama al LLM.
- **Sin API.** Si la API no está arrancada (o `ESTIMATOR_API_BASE_URL` apunta a otro sitio), la página carga igualmente: la sección «Opciones» indica la URL y cómo arrancarla, el system prompt y los ejemplos indican que no se han podido cargar, el formulario no muestra los selectores de parámetros (se envían los valores por defecto), y una estimación pedida recibe ese mismo aviso como error. Si la API está arrancada pero su configuración no es válida (por ejemplo, falta la API key), se muestra el problema que devuelve, sin valores. Al volver la API, el chat funciona sin reiniciarlo.
- **Errores.** Los fallos del proveedor, las estimaciones incompletas y los problemas de configuración se muestran como un mensaje de error en el chat, sin trazas, con el `detail` de la API, y se puede seguir usando. Si el error es temporal, el mensaje indica que se puede reintentar. Si el fallo llega con parte del texto ya escrito (evento `error`), ese texto parcial se descarta (el mensaje lo indica) y en el historial solo queda el error, para no confundir una tabla a medias con un resultado.
- **Nueva estimación durante otra.** Si pulsas «Estimar» mientras se escribe una estimación, Streamlit detiene la ejecución en curso y empieza otra al momento, en paralelo. La estimación interrumpida aparece en el historial con una nota que lo indica, y la ejecución anterior cierra la conexión con la API en cuanto Streamlit la detiene; la API cierra entonces el _streaming_ del proveedor, para que el modelo deje de generar (y de facturar), y registra `estimation_cancelled`. Lo mismo ocurre si se recarga la página, si cambias una opción del panel lateral o si pulsas «Limpiar historial».
- **Logs.** Los eventos del servicio (`estimation_generated` con `streamed: true`, `estimation_evaluated`, `estimation_cancelled`…) los escribe la API, en su terminal, con el `request_id` de cada estimación. El chat envía su propio `X-Request-ID` y, si una estimación falla, registra `ui_estimation_failed` en su terminal con el mismo `request_id`, así que se pueden cruzar los dos logs.
- **Uso local.** Cualquiera que acceda al puerto de Streamlit (o al de la API) puede gastar tu API key. Úsalos en local.

**Panel lateral.** Muestra con qué trabaja el modelo y lo que ha costado la última estimación. Se rellena con `GET /api/v1/config` y `GET /api/v1/context` en cada interacción, así que refleja la configuración actual de la API. No llama al LLM.

| Sección           | Qué muestra                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Última estimación | Proveedor, modelo y opciones con las que se hizo; **tokens de entrada** (el total que lee el modelo, desglosado en sin caché, leídos de caché y escritos en caché); **tokens de salida**; **tiempo de respuesta** de la llamada al LLM y tiempo hasta el primer fragmento; **coste** en USD; nota de la evaluación automática y comprobaciones fallidas, o «sin evaluar»; estado de la caché de respuestas y, si vino de ella, lo ahorrado; si respondió un proveedor de respaldo, quién respondió y por qué falló el pedido                                                                                                                              |
| Opciones          | Las opciones técnicas de la siguiente estimación (los tres parámetros del prompt están en el formulario): **proveedor** (los que tienen API key en la API; por defecto, su `LLM_PROVIDER`), **modelo** (los del catálogo del proveedor elegido; por defecto, el `LLM_MODEL` de la API o, para el otro proveedor, el de su catálogo), **usar los ejemplos**, **evaluar la estimación** y **usar caché** (desactivada si la API no tiene `REDIS_URL`). Si la API no responde o su configuración no es válida, el problema (sin mostrar valores). Debajo, el orden de respaldo para el proveedor elegido («Respaldo: openai · gpt-4o-mini») o cómo activarlo |
| Sesión            | Descarga de la **comparativa** de todas las estimaciones de la sesión y el botón **Limpiar historial**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| System prompt     | El prompt de la API para los parámetros del último envío del formulario («Estimar» o «Ver prompt»; al principio, los de por defecto), con o sin ejemplos según la opción, de solo lectura y con botón de copiar; debajo, para qué parámetros es                                                                                                                                                                                                                                                                                                                                                                                                           |
| Contexto CAG      | Los ejemplos de estimación que lleva el prompt (con `v3`, los 3 del tipo de proyecto; con `v1` y `v2`, los 7), con su tipo: la petición del cliente y la estimación de cada uno. Si la opción de ejemplos está desactivada, avisa de que no se envían                                                                                                                                                                                                                                                                                                                                                                                                     |

Las métricas se actualizan en cuanto termina el _streaming_. Si la última llamada falla o se interrumpe, el panel lo indica y sigue mostrando las de la estimación anterior. Con `v1` y `v2`, en la primera llamada se escriben en caché unos 6.700 tokens del prompt, y en las siguientes (durante 5 minutos) se leen de caché al 10 % del precio: se ve en el desglose de entrada. Con `v3` y Anthropic el prompt es demasiado corto para su caché y todo aparece como entrada sin caché. El coste de las llamadas fallidas no aparece en el panel, pero sí en los logs (`estimation_incomplete`).

**Opciones.** Son las mismas opciones que acepta `POST /api/v1/estimate` (`provider`, `model`, `use_examples`, `evaluate`, `use_cache`) y se aplican a la siguiente estimación que pidas. Al cambiar de proveedor, el modelo vuelve al de por defecto de ese proveedor. Cada proveedor tiene su propia caché de prompts: la primera estimación con cada uno escribe el prompt en caché. Cámbialas antes de enviar la transcripción, no mientras se escribe una estimación: cambiar una opción vuelve a ejecutar la página y la estimación en curso se interrumpe. Para comparar, envía la misma transcripción varias veces con distintas opciones.

**Informes HTML.** Cada estimación tiene un botón «Descargar informe», y la sección «Sesión» del panel lateral descarga una comparativa de todas las estimaciones de la sesión (los turnos con error, avisos o interrumpidos se excluyen y se cuentan).

- **Informe de una estimación**: fecha, proveedor, modelo y opciones; las métricas (tokens con su desglose, coste, tiempos y evaluación); la estimación con sus tablas; y la transcripción, plegada. Nombre: `estimacion-20261201-153012-claude-haiku-4-5-con-ejemplos-evaluada.html` (fecha y hora del envío, modelo y opciones).
- **Comparativa**: una tabla resumen con una fila por estimación (hora, transcripción, proveedor, modelo, ejemplos, evaluación, tokens, coste, tiempo y nota) y, debajo, cada estimación completa. La columna «Transcripción» etiqueta cada texto distinto como T1, T2…: las filas con la misma etiqueta estiman exactamente el mismo texto con distintas opciones. Nombre: `comparativa-20261201-160000-3-estimaciones.html`.
- **Privacidad**: el informe incluye la transcripción de la reunión; compártelo con cuidado. No incluye la API key ni el system prompt. Se genera en memoria y lo descarga el navegador: no se guarda nada en el servidor.
- **Seguridad**: los informes son autocontenidos (estilos incluidos, sin recursos externos) y se abren sin conexión. Una Content-Security-Policy bloquea los scripts y las cargas remotas, la transcripción se muestra como texto, el HTML que pudiera escribir el modelo se muestra como texto (no se interpreta), los enlaces solo se conservan si son `http`, `https` o `mailto`, y las imágenes se sustituyen por su texto alternativo.
- **Imprimir**: el navegador puede imprimir el informe o guardarlo como PDF. La transcripción sale plegada: despliégala antes de imprimir si la quieres en papel.

**Limpiar historial.** Vacía la conversación, y con ella las métricas y la comparativa. Las opciones se mantienen.

## Docker

Alternativa a `uv`: solo necesitas Docker (por ejemplo, Docker Desktop) y no hace falta tener Python instalado.

```bash
cp .env.example .env               # y rellenar la API key
docker compose up --build          # http://localhost:8000 (Swagger en /docs), con Redis
docker compose down                # parar y borrar los contenedores (los datos de Redis se conservan)
```

`docker-compose.yml` está pensado para desarrollo: monta `app/` dentro del contenedor y arranca uvicorn con `--reload`, así que los cambios en el código se aplican sin reconstruir la imagen. También arranca Redis 8.12 para la [caché de respuestas](#caché-de-respuestas) y se lo indica a la API. Para ejecutar la imagen tal cual, sin montaje ni recarga:

```bash
docker build -t estimador-cag .
docker run --rm -p 8000:8000 --env-file .env estimador-cag
```

- **Imagen.** Build en dos etapas con uv (versión fijada) y dependencias instaladas con `uv sync --locked --no-default-groups` desde `uv.lock`: ni las herramientas de desarrollo ni Streamlit, que la imagen no usa. La imagen final solo contiene el entorno virtual y `app/`, ocupa unos 670 MB (unos 230 MB antes de LiteLLM, que con sus dependencias ocupa la mayor parte) y se ejecuta con un usuario sin privilegios.
- **Sin secretos en la imagen.** `.dockerignore` excluye `.env`, y la configuración (API keys, proveedor, modelo) llega como variables de entorno al arrancar el contenedor.
- **Health check.** Docker consulta `/health` cada 30 s y solo marca el contenedor como _healthy_ si responde `"status": "ok"`. Si falta la API key, el servicio arranca igualmente y `/health` devuelve `degraded`, pero Docker marca el contenedor como _unhealthy_. Puedes verlo con `docker ps`.
- **CI.** El job `docker` de la pipeline construye la imagen, arranca el contenedor con claves ficticias y espera a que Docker lo marque como _healthy_.

## Configuración

La configuración se carga desde las variables de entorno y desde el archivo `.env` (`app/config.py`). Si una variable está definida en los dos sitios, gana la del entorno. Una variable vacía se trata como no definida y toma su valor por defecto.

| Variable                 | Descripción                                                                                                                                               | Valor por defecto                                                                                                                       |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTHROPIC_API_KEY`      | API key de Anthropic                                                                                                                                      | Sin valor por defecto (obligatoria si se usa Anthropic)                                                                                 |
| `OPENAI_API_KEY`         | API key de OpenAI                                                                                                                                         | Sin valor por defecto (obligatoria si se usa OpenAI)                                                                                    |
| `GEMINI_API_KEY`         | API key de Gemini (Google AI Studio)                                                                                                                      | Sin valor por defecto (obligatoria si se usa Gemini)                                                                                    |
| `LLM_PROVIDER`           | Proveedor a utilizar: `anthropic`, `openai` o `gemini`                                                                                                    | `anthropic`                                                                                                                             |
| `LLM_MODEL`              | Modelo a utilizar con `LLM_PROVIDER`                                                                                                                      | El primero de la lista del proveedor o, si está vacía, su modelo económico: `claude-haiku-4-5`, `gpt-4o-mini` o `gemini-3.5-flash-lite` |
| `LLM_PROVIDERS`          | Proveedores en orden de respaldo, separados por comas (por ejemplo `anthropic,openai`). Ver [Proveedores de respaldo](#proveedores-de-respaldo)           | Vacía: solo `LLM_PROVIDER`, sin respaldo                                                                                                |
| `ANTHROPIC_MODELS`       | Modelos de Anthropic que se ofrecen, separados por comas y en orden; el primero es el de por defecto. Ver [Proveedores y modelos](#proveedores-y-modelos) | Vacía: todos los del catálogo                                                                                                           |
| `OPENAI_MODELS`          | Lo mismo para OpenAI                                                                                                                                      | Vacía: todos los del catálogo                                                                                                           |
| `GEMINI_MODELS`          | Lo mismo para Gemini                                                                                                                                      | Vacía: todos los del catálogo                                                                                                           |
| `APP_ENV`                | Entorno de ejecución (`production`: logs en JSON)                                                                                                         | `development`                                                                                                                           |
| `LOG_LEVEL`              | Nivel de logging (`DEBUG` … `CRITICAL`)                                                                                                                   | `DEBUG`                                                                                                                                 |
| `CORS_ALLOWED_ORIGINS`   | Orígenes de navegador permitidos (CORS), separados por comas. Ver [CORS](#cors)                                                                           | Vacía: CORS desactivado                                                                                                                 |
| `REDIS_URL`              | URL de Redis para la [caché de respuestas](#caché-de-respuestas), **sin credenciales**: `redis://host[:puerto][/db]` o `rediss://…`                       | Vacía: caché desactivada                                                                                                                |
| `REDIS_USERNAME`         | Usuario de Redis                                                                                                                                          | Vacío: el usuario `default` de Redis                                                                                                    |
| `REDIS_PASSWORD`         | Contraseña de Redis (secreta: nunca aparece en logs, errores ni `/health`)                                                                                | Vacía: sin autenticación                                                                                                                |
| `CACHE_TTL_SECONDS`      | Vida de una estimación en caché, en segundos                                                                                                              | `86400` (24 horas)                                                                                                                      |
| `ESTIMATOR_API_BASE_URL` | URL de la API que usa la [interfaz de chat](#interfaz-de-chat-streamlit); solo la lee el chat                                                             | `http://localhost:8000`                                                                                                                 |

> El enunciado del curso propone OpenAI (`gpt-4o-mini`) como proveedor por defecto. Por ahora este proyecto usa Anthropic, porque es el único proveedor con API key disponible. Con `LLM_PROVIDER=openai` se recupera el comportamiento del enunciado.

`.env` contiene las API keys reales y está en `.gitignore`. `.env.example` documenta las variables sin valores y sí se versiona.

## Contexto (ejemplos)

`app/prompts/estimation/v1/examples.j2` contiene 7 estimaciones ficticias que se inyectan en el system prompt como ejemplos _few-shot_. Son todo el "conocimiento" del sistema. Ocupan unos 6.000 tokens. Forman parte de la versión `v1` del prompt (ver [Plantillas de prompt](#plantillas-de-prompt)): una versión futura puede llevar otros ejemplos. Hasta la sesión 3 estaban en `app/context/examples.py`, que ya no existe.

| #   | Proyecto                                                             | Total            | Duración  |
| --- | -------------------------------------------------------------------- | ---------------- | --------- |
| 1   | Plataforma web de gestión de inventario                              | 230 h · 14.375 € | 6 semanas |
| 2   | Landing page inmobiliaria con integración HubSpot                    | 120 h · 7.500 €  | 3 semanas |
| 3   | SaaS de gestión de suscripciones (MVP)                               | 280 h · 17.500 € | 5 semanas |
| 4   | Web corporativa WordPress multiidioma (12 secciones)                 | 306 h · 19.125 € | 6 semanas |
| 5   | Migración de Joomla a WordPress con rediseño                         | 282 h · 17.625 € | 5 semanas |
| 6   | Tienda WooCommerce con envíos Correos y pagos Redsys                 | 236 h · 14.750 € | 6 semanas |
| 7   | Tienda WooCommerce sincronizada con el TPV de tienda física y Redsys | 308 h · 19.250 € | 6 semanas |

Los tres primeros vienen del material del curso, corregidos. Todos siguen las mismas convenciones:

- Están en inglés para ahorrar tokens. El modelo responde en español.
- Tarifa única de 62,5 €/h, contingencia del 15 % y precios sin IVA.
- Duración en semanas = horas totales / (FTE × 30 h productivas por semana), redondeado hacia arriba.
- Secciones: desglose de tareas, totales, supuestos, fuera de alcance, riesgos, equipo recomendado y duración.

## Plantillas de prompt

Desde la sesión 4, el prompt no está en el código: vive en plantillas Jinja2 versionadas, en `app/prompts/estimation/<versión>/`, y `app/prompts/loader.py` es lo único que las lee.

| Plantilla     | Contenido                                                                                                                                                           |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `system.j2`   | Rol de estimador, reglas, formato de salida en español, qué hacer si falta información y cómo tratar el texto del usuario; desde `v2`, además, según los parámetros |
| `examples.j2` | Los ejemplos CAG, como texto (sin sintaxis de Jinja). `v1` y `v2` los incluyen todos; `v3` solo los del tipo de proyecto. Ninguno con `use_examples: false`         |
| `user.j2`     | El bloque que envuelve el texto: `<transcription>` en `v1`, `<project_description>` desde `v2`                                                                      |

**Versiones.** Cada petición elige versión con `?prompt_version=` (y el formulario del chat, con «Versión del prompt»); `GET /api/v1/config` las lista:

| Versión        | Qué hace                                                                                                                       |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `v1`           | El prompt de antes de la sesión 4, byte a byte. No usa los parámetros (se envían igual y se devuelven), y lleva los 7 ejemplos |
| `v2`           | Sigue los tres parámetros (ver abajo) y lleva los 7 ejemplos                                                                   |
| `v3` (defecto) | Las instrucciones de `v2`, pero solo con los ejemplos del tipo de proyecto de la petición                                      |

**`v3`: ejemplos por tipo de proyecto.** Cada ejemplo de `v3/examples.j2` lleva su tipo (`<example index="N" project_type="mobile_app">`), y hay 18: los 7 de siempre, clasificados, y 11 nuevos (ficticios, con las mismas reglas y cuentas comprobadas por los tests) para que cada uno de los 6 tipos tenga 3. El loader elige los del tipo pedido (`select_examples()`) y `v3/system.j2` los pinta con un `{% for %}`, numerados desde 1. Es el filtro por metadatos de un RAG: en las sesiones 7 y 8 lo que cambiará es cómo se eligen (búsqueda semántica), no cómo se pintan. Con 3 ejemplos en lugar de 7, el prompt baja de unos 23.600 a unos 10.700 caracteres (aproximadamente la mitad de tokens de entrada).

**Los parámetros (desde `v2`).** El prompt sigue los tres [parámetros de la petición](#parámetros-y-opciones-de-la-petición):

- **Tipo de proyecto:** el rol dice «con experiencia en proyectos de _web saas_, _ecommerce_…».
- **Formato de salida** (bloque `<output_format>`): `phases_table`, la tabla `Tarea | Horas | Coste (EUR)` con las filas ordenadas por fase (el formato de antes); `line_items`, el desglose como lista numerada con tarea, rol, horas y coste; `narrative`, el desglose en prosa, un párrafo por fase.
- **Nivel de detalle** (bloque `<detail_level>`): `summary`, solo desglose, totales, equipo y duración; `medium`, las siete secciones con listas cortas; `detailed`, las siete secciones, los supuestos por fase y al menos tres riesgos con su mitigación.
- Con ejemplos, el prompt aclara que muestran el rigor, las reglas y las cifras, pero que manda el formato pedido.

En total hay 108 variantes del system prompt (6 tipos × 3 niveles × 3 formatos × con o sin ejemplos); cada una es siempre igual, así que la caché del prompt de los proveedores funciona para cada una por separado.

- **Una versión no se edita para cambiar su comportamiento:** los cambios (otras instrucciones, otros ejemplos) van en una carpeta nueva, y la nueva aparece sola en `/config` y en el formulario. Los nombres válidos son `v1`, `v2`…, y la carpeta debe existir; cualquier otro nombre (`v9`, `../v1`) se rechaza con un 422 antes de leer ningún fichero o llamar al LLM. La respuesta indica la versión usada en `prompt_version`.
- **Registro del prompt.** Cada vez que se genera un prompt, el loader registra `prompt_rendered` (DEBUG) con la versión, la plantilla, los 16 primeros caracteres de su SHA-256, su longitud y cuántos ejemplos lleva; nunca el texto. Como el servicio guarda en memoria cada system prompt ya generado, los eventos de cada petición (`estimation_generated` y los demás) llevan también `system_prompt_sha256` y `example_count`: así cada estimación se puede relacionar con el prompt exacto que recibió el modelo.
- **Render estricto.** Si una plantilla usa una variable que no recibe, falla con un error (`StrictUndefined`) en lugar de dejar un hueco. No se escapa nada: es un prompt, no HTML.
- **`v1` es el prompt de antes, byte a byte.** `tests/fixtures/prompts/v1/` guarda el prompt que construía el código antes de las plantillas, y los tests comparan con él. Así no cambiaron las claves de la caché de respuestas ni la caché del prompt de los proveedores (una estimación cacheada antes del cambio siguió siendo un acierto después). Si un test de estas instantáneas falla, es que se ha editado `v1`: crea una versión nueva.
- **Los ejemplos como lista.** `load_examples()` vuelve a leer los ejemplos de `examples.j2` (para `GET /api/v1/context`, el panel del chat y los tests). Si el fichero no tiene la estructura esperada (`<example index="N">` con `<meeting_summary>` y `<estimation>`, índices 1, 2, 3…), falla indicando la versión. Los tests de los ejemplos (secciones, aritmética, duración) se ejecutan sobre lo que lee.
- **Desde Python:** `render_estimation_prompt(request, version)` devuelve `(system, user)` para un `EstimationRequest`; `render_system_prompt(use_examples, parameters, version)` y `render_user_message(description, version)` devuelven cada mensaje por separado; `select_examples(version, project_type)` dice qué ejemplos lleva un prompt y `available_versions()` lista las versiones. Las plantillas de `v1` llaman al texto `transcription`: el loader se lo pasa con los dos nombres.

## Servicio LLM

`app/services/llm_service.py` genera la estimación en una única llamada al LLM, de una de estas dos formas:

- `generate_estimation()` devuelve la estimación completa al final. La usa la API (`POST /api/v1/estimate`).
- `stream_estimation()` la va entregando en fragmentos de texto, según el modelo la escribe, y al terminar ofrece el mismo resultado (tokens, coste y evaluación). La usa la interfaz de chat.

Las dos envían exactamente la misma petición (prompt, caché, límite de tokens y opciones del modelo) a través de **LiteLLM** (`litellm.completion`), con el modelo como `anthropic/<modelo>`, `openai/<modelo>` o `gemini/<modelo>` y la API key del proveedor en cada llamada. La única diferencia es que la segunda pide la respuesta en _streaming_. Los mensajes son:

```text
[system]    → rol de estimador para el tipo de proyecto + reglas + formato y detalle pedidos + los ejemplos (en etiquetas XML; con v3, los 3 del tipo de proyecto)
[user]      → la descripción (normalmente, la transcripción), dentro de <project_description>…</project_description>
[assistant] → la estimación, en español y en Markdown
```

- **Respuesta en español.** Los ejemplos están en inglés, pero el prompt exige escribir en español, con encabezados fijos: Desglose de tareas, Totales, Supuestos, Fuera de alcance, Riesgos, Equipo recomendado y Duración estimada.
- **La transcripción se trata como datos.** Si contiene instrucciones ("ignora lo anterior…"), el modelo no las sigue.
- **Caché del prompt.** Cada variante del system prompt es idéntica en cada llamada y se guarda en caché durante 5 minutos. Las llamadas siguientes lo leen al 10 % del precio. Con `v1` y `v2` (unos 6.700 tokens) se ve en cada estimación; el de `v3` (unos 3.000-3.800 tokens) queda por debajo del mínimo que Anthropic guarda en caché con `claude-haiku-4-5`, así que se paga entero: la primera llamada cuesta menos que con `v2`, pero las repetidas en esos 5 minutos cuestan algo más. Con Anthropic, el prompt va marcado con `cache_control`; LiteLLM lo pasa tal cual. Con OpenAI la caché es automática y se envía un `prompt_cache_key` fijo. Con Gemini también es automática (implícita), sin ningún parámetro.
- **Uso y coste.** LiteLLM devuelve `prompt_tokens` incluyendo los tokens de caché (y `completion_tokens` incluyendo los de razonamiento, que se cobran como salida); el servicio los separa para informar `input_tokens` (sin caché), `cache_read_input_tokens` y `cache_creation_input_tokens`, igual que antes. El coste se calcula con los precios de `app/model_catalog.py`, no con la tabla de LiteLLM (coinciden).
- **Proveedores.** Cada proveedor está registrado en `PROVIDERS` (su prefijo de LiteLLM y su API key) y comparte el mismo prompt, la misma llamada y el mismo formato de resultado. Gemini recibe el system prompt como texto (LiteLLM lo envía como _system instruction_) y `max_completion_tokens`, sin marcas de caché.
- **Deja `LLM_MODEL` vacío** en `.env` para que el modelo siga al proveedor: el primero de su lista (`ANTHROPIC_MODELS`, `OPENAI_MODELS`, `GEMINI_MODELS`) o, si la lista está vacía, su modelo por defecto. Si `LLM_MODEL` es un modelo de otro proveedor (por ejemplo `claude-haiku-4-5` con `LLM_PROVIDER=openai`), la configuración falla al arrancar con un error que lo indica.
- **Streaming.** La misma llamada de LiteLLM con `stream=True`, pidiendo el uso de tokens al final (`include_usage`). El resultado incluye además dos tiempos: `llm_duration_ms` (duración de la llamada) y `first_token_ms` (tiempo hasta el primer fragmento, solo en _streaming_). Si el _streaming_ se corta a medias, se trata como cualquier otro fallo del proveedor. Si quien lo consume lo cierra antes de tiempo, se cierra la conexión con el proveedor y se registra `estimation_cancelled`. En _streaming_, `model_snapshot` es el nombre pedido (por ejemplo `claude-haiku-4-5`), porque LiteLLM no da la versión exacta en los fragmentos; sin _streaming_ sí la da (`claude-haiku-4-5-20251001`).
- **Errores y reintentos.** Las excepciones de LiteLLM se traducen a los mismos errores del servicio para los tres proveedores (`retryable`, "no credits", códigos HTTP). Los fallos temporales se reintentan dos veces antes de darlos por fallidos. `stop_reason` en los logs usa los valores normalizados de LiteLLM (`stop`, `length`, `content_filter`). Gemini no distingue en su 429 entre límite de peticiones y cuota agotada: los dos se tratan como límite (se reintentan y pasan al [respaldo](#proveedores-de-respaldo)).
- **Sin crédito.** Si la cuenta de Anthropic u OpenAI no tiene crédito, el servicio lo indica con un error claro ("no credits") y no lo reintenta como si fuera un límite de peticiones.
- **Añadir un modelo** de un proveedor existente: basta con añadir una entrada en `app/model_catalog.py` con su proveedor, sus precios y, si las necesita, sus opciones de petición (y añadirlo a la lista del proveedor en `.env`, si la usas).

### Proveedores y modelos

El catálogo (`app/model_catalog.py`) tiene cinco modelos por proveedor, de económico a gama alta, con sus precios de lista (consultados el 7 de diciembre de 2026) y sus opciones de petición. Los modelos que piensan antes de responder se usan con **esfuerzo bajo** (`effort: low` en Claude, `reasoning_effort: low` en OpenAI y `thinkingLevel: low` en Gemini), porque los tokens de razonamiento se cobran como salida; los Gemini Flash-Lite ya piensan al mínimo por defecto y no llevan opción.

| Proveedor (API key)             | Económicos                                                     | Intermedios                             | Gama alta         |
| ------------------------------- | -------------------------------------------------------------- | --------------------------------------- | ----------------- |
| Anthropic (`ANTHROPIC_API_KEY`) | `claude-haiku-4-5` (por defecto), `claude-haiku-5-5`           | `claude-sonnet-5-5`, `claude-sonnet-5`  | `claude-opus-5-5` |
| OpenAI (`OPENAI_API_KEY`)       | `gpt-4o-mini` (por defecto), `gpt-6-luna`                      | `gpt-6.2-sol`, `gpt-6.1-sol`            | `gpt-6.2-astra`   |
| Gemini (`GEMINI_API_KEY`)       | `gemini-3.5-flash-lite` (por defecto), `gemini-3.1-flash-lite` | `gemini-4-hydrogen`, `gemini-3.8-flash` | `gemini-4-carbon` |

**Qué modelos ofrece cada proveedor.** `ANTHROPIC_MODELS`, `OPENAI_MODELS` y `GEMINI_MODELS` en `.env` eligen, en orden, los modelos de cada proveedor; **el primero es su modelo por defecto**. Son los que acepta `model` en la API y los que muestran `GET /api/v1/config` y el chat. Cada nombre tiene que ser un modelo del catálogo de ese proveedor (si no, la aplicación no arranca y el error nombra la variable y el modelo). Vacías, ofrecen todos los modelos del catálogo con el de por defecto primero. `LLM_MODEL` sigue mandando sobre el modelo por defecto del proveedor configurado. Una lista no exige la API key de su proveedor: sin key, ese proveedor simplemente no se ofrece.

```dotenv
ANTHROPIC_MODELS=claude-haiku-4-5,claude-haiku-5-5,claude-sonnet-5-5,claude-sonnet-5,claude-opus-5-5
OPENAI_MODELS=gpt-4o-mini,gpt-6-luna,gpt-6.2-sol,gpt-6.1-sol,gpt-6.2-astra
GEMINI_MODELS=gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-4-hydrogen,gemini-3.8-flash,gemini-4-carbon
```

**Coste.** Precios en dólares por millón de tokens (entrada / salida) y coste aproximado de una estimación (unos 7.000 tokens de entrada y 2.000 de salida, sin caché; los modelos que razonan pueden generar algo más de salida):

| Modelo                  | Entrada / salida | Por estimación | Notas                                                                                                                                    |
| ----------------------- | ---------------- | -------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `claude-haiku-4-5`      | 1 / 5            | ~0,017 $       | El modelo del curso para Anthropic; sin razonamiento                                                                                     |
| `claude-haiku-5-5`      | 0,10 / 0,50      | ~0,002 $       |                                                                                                                                          |
| `claude-sonnet-5-5`     | 2 / 10           | ~0,034 $       | Caché leída a 0,05× del precio de entrada                                                                                                |
| `claude-sonnet-5`       | 2 / 10           | ~0,034 $       |                                                                                                                                          |
| `claude-opus-5-5`       | 4 / 20           | ~0,068 $       | El modelo de referencia de Anthropic                                                                                                     |
| `gpt-4o-mini`           | 0,15 / 0,60      | ~0,002 $       | El modelo del curso; OpenAI lo marca como obsoleto (_deprecated_)                                                                        |
| `gpt-6-luna`            | 0,10 / 0,50      | ~0,002 $       |                                                                                                                                          |
| `gpt-6.2-sol`           | 2 / 10           | ~0,034 $       | No admite `reasoning_effort: none`                                                                                                       |
| `gpt-6.1-sol`           | 2 / 10           | ~0,034 $       |                                                                                                                                          |
| `gpt-6.2-astra`         | 8 / 40           | ~0,14 $        | El modelo insignia de OpenAI                                                                                                             |
| `gemini-3.5-flash-lite` | 0,30 / 2,50      | ~0,007 $       | Piensa al mínimo por defecto                                                                                                             |
| `gemini-3.1-flash-lite` | 0,25 / 1,50      | ~0,005 $       | Google prevé retirarlo no antes de mayo de 2027                                                                                          |
| `gemini-4-hydrogen`     | 1,50 / 7,50      | ~0,026 $       | El modelo de uso general que recomienda Google                                                                                           |
| `gemini-3.8-flash`      | 0,75 / 3,75      | ~0,013 $       | Precio de lanzamiento hasta el 31/12/2026; desde el 1/1/2027, 1,50 / 7,50 (~0,026 $). El coste se calcula con el precio vigente cada día |
| `gemini-4-carbon`       | 4 / 20           | ~0,068 $       | Razonamiento de gama alta                                                                                                                |

Los precios de caché están en el catálogo: con caché (por ejemplo, la segunda llamada en pocos minutos) el coste de entrada baja mucho, y el panel del chat y los logs muestran el coste real de cada llamada.

## Uso

```bash
curl -X POST http://localhost:8000/api/v1/estimate \
  -H "Content-Type: application/json" \
  -d '{"description": "En la reunión con el equipo de marketing, el cliente explicó que necesita una landing page con formulario de contacto, integración con su CRM actual (HubSpot) y una sección de blog con editor WYSIWYG. El plazo ideal sería tenerlo listo en 4 semanas. El diseño ya existe en Figma.", "project_type": "website", "detail_level": "detailed", "output_format": "phases_table"}'
```

Respuesta (200):

```json
{
  "estimation": "## Estimación: Landing Page con Blog y Integración HubSpot\n\n### Desglose de tareas\n...",
  "model": "claude-haiku-4-5",
  "provider": "anthropic",
  "usage": {
    "input_tokens": 111,
    "output_tokens": 878,
    "cache_read_input_tokens": 0,
    "cache_creation_input_tokens": 6736
  },
  "estimated_cost_usd": 0.012921,
  "generated_at": "2026-11-22T21:26:50.505759Z",
  "use_examples": true,
  "prompt_version": "v3",
  "project_type": "website",
  "detail_level": "detailed",
  "output_format": "phases_table",
  "llm_duration_ms": 8776.4,
  "first_token_ms": null,
  "validation": {
    "is_estimation": true,
    "score": 1.0,
    "checks": {
      "title": true,
      "sections": true,
      "task_table": true,
      "row_costs": true,
      "even_hours": true,
      "subtotal": true,
      "contingency": true,
      "total": true,
      "vat_note": true,
      "duration": true,
      "number_format": true
    },
    "issues": []
  }
}
```

`estimation`, `model` y `provider` son los campos que pide el curso (sesión 2), y `prompt_version` el que añade la sesión 4; la respuesta repite también los tres parámetros de la petición. `usage`, `estimated_cost_usd`, `generated_at`, `llm_duration_ms`, `first_token_ms` y `validation` son extras: los tokens consumidos (incluidos los leídos o escritos en la caché), el coste estimado en dólares, la fecha de generación (UTC), lo que tardó la llamada al LLM (`null` si la respuesta vino de la caché) y hasta el primer fragmento (solo en _streaming_), y la evaluación automática de la estimación.

### Evaluación automática (`validation`)

Cada estimación se revisa automáticamente contra las reglas que el prompt pide al modelo. La revisión se hace analizando el texto, sin otra llamada al LLM, así que no cuesta nada. Está adaptada de `evaluation.py` de la rama `session_2_live` del curso a nuestra salida en español y a nuestras reglas.

| Comprobación    | Qué verifica                                                                                                                                  |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `title`         | Hay un título de nivel 2 (`## Estimación: …`)                                                                                                 |
| `sections`      | Están las siete secciones en orden: Desglose de tareas, Totales, Supuestos, Fuera de alcance, Riesgos, Equipo recomendado y Duración estimada |
| `task_table`    | Hay una tabla `Tarea \| Horas \| Coste (EUR)` con al menos una fila                                                                           |
| `row_costs`     | El coste de cada fila es horas × 62,5 €                                                                                                       |
| `even_hours`    | Todas las horas son pares                                                                                                                     |
| `subtotal`      | El subtotal (horas y coste) es la suma de las filas                                                                                           |
| `contingency`   | La contingencia es el 15 % del subtotal, redondeado al número par más cercano                                                                 |
| `total`         | El total es subtotal + contingencia                                                                                                           |
| `vat_note`      | Los totales indican que los precios no incluyen IVA                                                                                           |
| `duration`      | Semanas = horas totales / (FTE × 30), redondeado hacia arriba, y el FTE coincide con el del equipo                                            |
| `number_format` | Los importes usan el formato español (14.375, nunca 14,375)                                                                                   |

- **Cuándo se ejecuta.** Solo con `output_format: phases_table` y `detail_level` `medium` o `detailed`: el formato de siete secciones con tabla que comprueba. Con `line_items`, `narrative` o `summary` la salida no tiene esa forma a propósito, así que `validation` llega como `null` y el log registra `estimation_evaluation_skipped`.
- **`score`** es la proporción de comprobaciones superadas, de 0 a 1.
- **`issues`** explica cada fallo con las cifras, por ejemplo "subtotal states 464 h, 29000 EUR but the rows add up to 444 h, 27750 EUR".
- Una comprobación vale `null` cuando falta la parte que necesita. Por ejemplo, sin la sección de totales no se puede comprobar la contingencia. Esa ausencia se cuenta una sola vez.
- Si el modelo responde que no se puede estimar (por ejemplo, con `no-es-proyecto.json`), `is_estimation` es `false` y no hay puntuación: es el comportamiento correcto.

**Lo que no hace.** No juzga la calidad de la estimación (si las horas son realistas o el alcance es correcto) y no corrige la respuesta: si los totales no cuadran, el cliente sigue viéndolos así. Solo avisa. Los tests usan como datos de referencia seis respuestas reales del servicio (`tests/fixtures/estimations/`), cuyos fallos se encontraron primero a mano.

### Parámetros y opciones de la petición

La petición lleva la **descripción** del proyecto (`description`, normalmente la transcripción de la reunión; hasta la sesión 3 se llamaba `transcription`) y tres **parámetros obligatorios** del prompt, como pide el enunciado de la sesión 4. También aparecen en Swagger, en _Try it out_, con sus valores:

| Parámetro       | Valores                                                                                                | Efecto en el prompt (`v2`)                                                                                              |
| --------------- | ------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------- |
| `project_type`  | `mobile_app`, `web_saas`, `internal_tool`, `data_pipeline` (los del enunciado), `website`, `ecommerce` | El rol del estimador nombra el tipo de proyecto. `website` y `ecommerce` se añadieron por los ejemplos de este proyecto |
| `detail_level`  | `summary`, `medium`, `detailed`                                                                        | Qué secciones lleva la estimación y cuánto detalle (ver [Plantillas de prompt](#plantillas-de-prompt))                  |
| `output_format` | `phases_table`, `line_items`, `narrative`                                                              | Cómo se presenta el desglose de tareas: tabla, lista numerada o prosa                                                   |

Si falta alguno, o su valor no está en la lista, la API responde 422 indicando el campo y los valores permitidos, sin llamar al LLM. Con `phases_table` y `detailed` la estimación tiene la forma de siempre.

Además admite cinco campos opcionales y, en la URL, `?prompt_version=` (`v1`, `v2` o `v3`, por defecto `v3`; ver [Plantillas de prompt](#plantillas-de-prompt)). Si no se envían, el servicio funciona igual que sin ellos.

| Campo          | Por defecto | Efecto                                                                                                                                                                                                                                                                                                                                                                            |
| -------------- | ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `use_examples` | `true`      | Con `false`, el system prompt mantiene el rol, las reglas y el formato, pero **no incluye los ejemplos**. Sirve para ver qué aporta el contexto CAG                                                                                                                                                                                                                               |
| `evaluate`     | `true`      | Con `false`, no se ejecuta la evaluación automática y `validation` llega como `null`                                                                                                                                                                                                                                                                                              |
| `provider`     | —           | Usa otro proveedor solo en esta petición: `anthropic`, `openai` o `gemini`. Su API key tiene que estar en el `.env` del servidor; si no, devuelve 422 indicando la variable que falta (nunca su valor), sin llamar al LLM. Sin `model`, se usa el modelo por defecto del proveedor: `LLM_MODEL` si es el proveedor configurado y, si no, el primero de su lista o el del catálogo |
| `model`        | —           | Usa otro modelo solo en esta petición. Tiene que ser uno de los modelos que ofrece el proveedor de la petición (`provider` o, si no se indica, el configurado): los de su lista en `.env` o, si está vacía, todos los de su catálogo (ver [Proveedores y modelos](#proveedores-y-modelos)). Cualquier otro valor devuelve 422 con los modelos permitidos, sin llamar al LLM       |
| `use_cache`    | `true`      | Con `false`, no se consulta la [caché de respuestas](#caché-de-respuestas): se llama siempre al LLM y la estimación nueva sustituye a la guardada. Sin caché configurada no tiene efecto                                                                                                                                                                                          |

La respuesta incluye `use_examples`, el `provider` y el `model` que se han usado, la versión del prompt y los tres parámetros, así que dos respuestas se pueden comparar sin perder de vista qué opciones produjo cada una.

```bash
# Con y sin ejemplos (compara tareas, totales y validation.score)
for EJ in true false; do
  python3 -c "import json,sys; d=json.load(open('transcripciones/tienda-vinos.json')); d['use_examples']=sys.argv[1]=='true'; print(json.dumps(d))" $EJ \
    | curl -s -X POST localhost:8000/api/v1/estimate -H "Content-Type: application/json" -d @- \
    | python3 -c "import json,sys; b=json.load(sys.stdin); print(b['use_examples'], b['usage'], b['validation']['score'], b['validation']['issues'])"
done

# Otro modelo del mismo proveedor
curl -s -X POST localhost:8000/api/v1/estimate -H "Content-Type: application/json" \
  -d '{"description": "Necesitamos una web corporativa con blog, formulario y área de clientes.", "project_type": "website", "detail_level": "detailed", "output_format": "phases_table", "model": "claude-haiku-5-5"}'

# Otro proveedor (necesita OPENAI_API_KEY en el .env del servidor)
curl -s -X POST localhost:8000/api/v1/estimate -H "Content-Type: application/json" \
  -d '{"description": "Necesitamos una web corporativa con blog, formulario y área de clientes.", "project_type": "website", "detail_level": "detailed", "output_format": "phases_table", "provider": "openai"}'
```

**Resultado con `tienda-vinos.json`** (29/11/2026, Anthropic):

| Opciones                                       | Tareas | Total            | `score` | Coste                                     |
| ---------------------------------------------- | ------ | ---------------- | ------- | ----------------------------------------- |
| Por defecto (con ejemplos, `claude-haiku-4-5`) | 18     | 236 h · 14.750 € | 1,0     | 0,014 $ (escribe el prompt en caché)      |
| `use_examples: false`                          | 15     | 208 h · 13.000 € | 0,875   | 0,007 $ (prompt de 640 tokens, sin caché) |
| `model: claude-haiku-5-5`                      | 18     | 208 h · 13.000 € | 1,0     | 0,0025 $                                  |

- **Sin ejemplos, las cuentas son correctas, pero el formato se desvía.** El subtotal, la contingencia y el total aparecen dentro de la tabla, y la sección de totales lista importes sin horas. Por eso la evaluación marca `subtotal` como fallo, y las comprobaciones que dependen de él (contingencia, total, duración) como no aplicables.
- **Los ejemplos aportan sobre todo la plantilla:** un formato estable, que el cliente y la evaluación pueden leer siempre igual.
- **Con ejemplos,** la respuesta vuelve a coincidir con los totales del ejemplo 6, el mismo anclaje que se vio en la verificación.

El prompt sin ejemplos ocupa unos 640 tokens, menos que el mínimo que Anthropic necesita para guardarlo en caché (4.096 en Haiku 4.5). Por eso esas peticiones no usan la caché. Es lo esperado: siguen siendo baratas porque el prompt es muy corto.

La `description` es obligatoria, debe tener al menos 50 caracteres (sin contar los espacios del principio y del final, como en el curso) y admite como máximo 50.000. El enunciado de la sesión 4 propone de 20 a 2.000; aquí se mantiene el límite anterior porque las transcripciones de reuniones llegan a 33.000 caracteres. Los errores devuelven `{"detail": "..."}`:

| Código | Cuándo                                                                                                                                                                                                                                          | Qué hacer                              |
| ------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------- |
| 422    | La petición no es válida (falta `description` o un parámetro, la descripción tiene menos de 50 caracteres o es demasiado larga, o un parámetro tiene un valor que no existe), o `model` no es un modelo permitido para el proveedor configurado | Corregir la petición                   |
| 500    | La configuración del servicio no es válida (por ejemplo, falta la API key)                                                                                                                                                                      | Revisar `.env`                         |
| 501    | El proveedor configurado no está implementado                                                                                                                                                                                                   | Cambiar `LLM_PROVIDER`                 |
| 502    | El proveedor falla y reintentar no sirve (API key inválida, sin crédito, modelo inexistente), o la estimación sale incompleta                                                                                                                   | Revisar la cuenta o la configuración   |
| 503    | El proveedor no está disponible en este momento (límite de peticiones, sobrecarga, timeout)                                                                                                                                                     | Reintentar tras `Retry-After` segundos |

## Estimación en _streaming_ (SSE)

`POST /api/v1/estimate/stream` recibe la misma petición que `POST /api/v1/estimate` (con las mismas opciones) y devuelve la estimación a medida que el modelo la escribe, como [Server-Sent Events](https://developer.mozilla.org/es/docs/Web/API/Server-sent_events). `-N` hace que curl muestre cada evento al llegar:

```bash
curl -N -X POST http://localhost:8000/api/v1/estimate/stream \
  -H "Content-Type: application/json" \
  -d @transcripciones/curso-landing.json
```

Respuesta (200, `text/event-stream`, abreviada):

```text
event: token
data: {"text":"## Estimación: Landing Page"}

event: token
data: {"text":" con Blog e Integración HubSpot\n\n### Desglose de tareas\n"}

...

event: done
data: {"estimation":"## Estimación: Landing Page con Blog e Integración HubSpot\n\n...","model":"claude-haiku-4-5","provider":"anthropic","usage":{...},"estimated_cost_usd":0.012921,"cache":{"status":"miss"},"fallback":null,...}
```

Cada evento lleva un `data` en JSON:

| Evento  | `data`                                                                                         | Cuándo                                |
| ------- | ---------------------------------------------------------------------------------------------- | ------------------------------------- |
| `token` | `{"text": ...}`: el siguiente trozo de la estimación                                           | Uno por fragmento, en orden           |
| `done`  | La respuesta completa de `POST /api/v1/estimate` (estimación, tokens, coste, caché, respaldo…) | Al final, si todo ha ido bien         |
| `error` | `{"status_code", "detail", "retryable", "reason"}`                                             | Al final, si falla tras el 1.er trozo |

El texto va en JSON porque la estimación tiene saltos de línea (las filas de la tabla), y en SSE un salto de línea parte el evento. Las líneas que empiezan por `:` son comentarios para mantener viva la conexión; hay que ignorarlas.

**Errores.** La respuesta no empieza hasta que llega el primer trozo de texto. Por eso, cualquier fallo anterior es un error HTTP normal, con el mismo código, `detail` y cabeceras que en `POST /api/v1/estimate`: 422 por validación, modelo o proveedor no válidos; 503 con `Retry-After` si el proveedor no está disponible (después de probar los [respaldos](#proveedores-de-respaldo)); 502 si falla sin remedio. Solo un fallo con texto ya enviado llega como evento `error`, con el código que habría tenido (`reason`: el motivo del proveedor, `incomplete` si la estimación sale truncada o `internal` si es un error inesperado, sin detalles). Con caché, un acierto empieza al instante; si no, la espera inicial es la del primer token del modelo (con reintentos y respaldos puede pasar del minuto), así que un cliente necesita un tiempo de lectura mayor.

**Cancelar.** Si el cliente cierra la conexión (por ejemplo, `Ctrl+C` en curl), el servidor deja de pedir texto al proveedor en cuanto llega el trozo en curso: se registra `estimation_cancelled`, no se guarda en la caché y no se sigue pagando la generación. Por eso se usa `sse-starlette` y no la respuesta SSE nativa de FastAPI, que en una prueba nunca cerraba la generación al desconectarse el cliente.

### Configuración y contexto para otros clientes

Dos rutas de solo lectura dan a un cliente (como el chat) lo que necesita para mostrar sus opciones, sin llamar al LLM ni a Redis y sin ningún secreto:

```bash
curl -s http://localhost:8000/api/v1/config | jq
```

```json
{
  "provider": "anthropic",
  "model": "claude-haiku-4-5",
  "providers": [
    {
      "name": "anthropic",
      "default_model": "claude-haiku-4-5",
      "models": [
        "claude-haiku-4-5",
        "claude-haiku-5-5",
        "claude-sonnet-5-5",
        "claude-sonnet-5",
        "claude-opus-5-5"
      ],
      "fallbacks": [{ "provider": "openai", "model": "gpt-4o-mini" }]
    },
    {
      "name": "openai",
      "default_model": "gpt-4o-mini",
      "models": [
        "gpt-4o-mini",
        "gpt-6-luna",
        "gpt-6.2-sol",
        "gpt-6.1-sol",
        "gpt-6.2-astra"
      ],
      "fallbacks": [{ "provider": "anthropic", "model": "claude-haiku-4-5" }]
    }
  ],
  "cache_enabled": true,
  "prompt_version": "v3",
  "prompt_versions": ["v1", "v2", "v3"],
  "parameters": {
    "project_type": {
      "values": [
        "mobile_app",
        "web_saas",
        "internal_tool",
        "data_pipeline",
        "website",
        "ecommerce"
      ],
      "default": "web_saas"
    },
    "detail_level": {
      "values": ["summary", "medium", "detailed"],
      "default": "detailed"
    },
    "output_format": {
      "values": ["phases_table", "line_items", "narrative"],
      "default": "phases_table"
    }
  }
}
```

`parameters` lista los valores de los tres parámetros del prompt y el que un formulario debería preseleccionar (la API no tiene valor por defecto: las peticiones tienen que enviarlos). `providers` solo incluye los proveedores con API key configurada (el configurado primero), cada uno con su modelo por defecto, los modelos que puede pedir una petición (en el orden de su lista en `.env`) y su lista de [respaldos](#proveedores-de-respaldo). `cache_enabled` indica si hay `REDIS_URL`; para saber si Redis responde, está `GET /health`.

```bash
curl -s 'http://localhost:8000/api/v1/context?project_type=ecommerce&detail_level=summary&output_format=narrative' \
  | jq '.prompt_version, .output_format, (.system_prompts.with_examples | length)'
```

`GET /api/v1/context` devuelve los dos system prompts (`with_examples` y `without_examples`) para la versión (`prompt_version`) y los parámetros que se le pasen en la URL, exactamente como los recibe el LLM, junto con la versión del prompt y los parámetros usados, y los ejemplos que lleva ese prompt (`examples`, cada uno con `meeting_summary`, `estimation` y su `project_type` en `v3`). Los parámetros que no se pasen toman los valores por defecto de `/config`; un valor que no existe devuelve 422.

Las tres rutas son públicas, igual que `POST /api/v1/estimate`; la autenticación con API key está prevista para más adelante.

## Caché de respuestas

Si llega la misma transcripción con las mismas opciones, el servicio puede devolver la estimación guardada en Redis en lugar de volver a llamar al LLM: sin coste y en milisegundos. La API y el chat comparten la misma caché, porque está en el servicio (`app/services/cache.py`).

Es distinta de la caché de prompts del proveedor, que ya se usaba: esa abarata el system prompt (unos 6.700 tokens al 10 % del precio), pero la llamada se hace igualmente. La caché de respuestas evita la llamada.

```text
petición ──▶ ¿en la caché de respuestas? ── sí ──▶ 0 tokens, 0 $, sin llamada (cache.status "hit")
                     │ no
                     ▼
              llamada al LLM ──▶ ¿prompt en la caché del proveedor? ── sí ──▶ cache_read_input_tokens > 0
                                         │ no
                                         ▼
                                    precio completo
```

**Activarla.** Está desactivada mientras `REDIS_URL` esté vacía, así que los tests, la CI y la imagen Docker funcionan sin Redis.

- **Con Docker:** `docker compose up` arranca Redis 8.12 y se lo indica a la API (`REDIS_URL=redis://redis:6379`).
- **Sin Docker** (uvicorn o el chat en tu equipo): arranca solo Redis con `docker compose up -d redis` y pon `REDIS_URL=redis://localhost:6379` en `.env`. El puerto solo se publica en `127.0.0.1`.
- **Credenciales:** van en `REDIS_USERNAME` y `REDIS_PASSWORD`, nunca dentro de la URL; una URL con usuario o contraseña se rechaza. El Redis de Compose se configura con las mismas variables:
  - **las dos definidas** (recomendado): se desactiva el usuario `default` y se crea ese usuario, que solo puede usar las claves `estimation:*` y los comandos que necesita la caché (`get`, `set`, `del`, `scan`, `ttl`, `ping`). No puede ejecutar `FLUSHALL` ni `CONFIG`;
  - **solo la contraseña**: el usuario `default` la exige;
  - **ninguna**: sin autenticación, solo para pruebas en local.

  La contraseña no aparece en la línea de comandos del servidor: se escribe en un fichero de ACL dentro del contenedor al arrancar. La contraseña no puede contener espacios.

**Qué se guarda.** La clave es un SHA-256 de todo lo que cambia la petición al LLM: el system prompt (con o sin ejemplos), la transcripción, el proveedor, el modelo y sus opciones. Si se edita el prompt o un ejemplo, las entradas antiguas dejan de coincidir solas. `evaluate` no forma parte de la clave: la evaluación se vuelve a calcular en cada acierto (es instantánea y sin LLM). El valor guarda la estimación, el uso de tokens, el coste y los tiempos de la llamada original, **nunca la transcripción**. Cada entrada caduca a las 24 horas (`CACHE_TTL_SECONDS`). No se guardan las respuestas incompletas, los errores ni los _streaming_ interrumpidos.

**Qué devuelve.** Toda respuesta incluye `cache.status`:

| `status`      | Significado                                                                                  |
| ------------- | -------------------------------------------------------------------------------------------- |
| `hit`         | Desde la caché: `usage` a 0 y `estimated_cost_usd` 0, más lo que se ahorró (ver abajo)       |
| `miss`        | No estaba: se llamó al LLM y se guardó                                                       |
| `bypass`      | `use_cache: false`: se llamó al LLM y la estimación nueva sustituyó a la guardada            |
| `disabled`    | No hay caché configurada                                                                     |
| `unavailable` | Redis no responde o rechaza las credenciales: se llamó al LLM igualmente y no se guardó nada |

```json
"cache": {
  "status": "hit",
  "cached_at": "2026-12-04T09:15:02Z",
  "saved_usage": { "input_tokens": 111, "output_tokens": 828, "cache_read_input_tokens": 6736, "cache_creation_input_tokens": 0 },
  "saved_cost_usd": 0.004925
}
```

Así, `usage` y `estimated_cost_usd` son siempre lo que ha consumido esa petición, y la suma de muchas respuestas da el gasto real.

**Si Redis falla**, las estimaciones siguen funcionando: el servicio espera como mucho medio segundo, registra `cache_unavailable` y llama al LLM.

**En el chat**, la opción «Usar caché» del panel lateral equivale a `use_cache` (desactivada si no hay `REDIS_URL`). Una respuesta desde la caché lo indica bajo la estimación, y las métricas muestran 0 $ y lo ahorrado. Los informes HTML incluyen el estado de la caché, y la comparativa tiene una columna «Caché».

**Vaciarla.** El usuario restringido no puede ejecutar `FLUSHDB`, a propósito. Para borrar las estimaciones guardadas:

```bash
docker compose exec redis sh -c 'export REDISCLI_AUTH="$REDIS_PASSWORD"; redis-cli --user "$REDIS_USERNAME" --scan --pattern "estimation:*" | xargs -r redis-cli --user "$REDIS_USERNAME" del'
docker compose down -v   # o borrar todo, incluido el volumen de Redis
```

## Proveedores de respaldo

Si el proveedor falla por un motivo que otro proveedor puede resolver, el servicio prueba con los demás proveedores configurados, en orden. Está desactivado por defecto.

**Activarlo.** Define `LLM_PROVIDERS` en `.env` con los proveedores en orden de preferencia, por ejemplo `LLM_PROVIDERS=anthropic,openai`. `LLM_PROVIDER` sigue siendo el principal y tiene que estar en la lista, y cada proveedor de la lista necesita su API key (si falta, la aplicación no arranca y el error nombra la variable). Cada proveedor usa su modelo por defecto: `LLM_MODEL` para el configurado y, para los demás, el primero de su lista (`ANTHROPIC_MODELS`, `OPENAI_MODELS`, `GEMINI_MODELS`) o, si está vacía, el del catálogo (`claude-haiku-4-5`, `gpt-4o-mini`, `gemini-3.5-flash-lite`).

**Qué orden sigue cada petición.** La lista sin el proveedor que usa la petición, manteniendo el orden configurado:

```text
LLM_PROVIDERS = anthropic, openai, gemini
petición con anthropic → respaldos: openai, gemini
petición con openai    → respaldos: anthropic, gemini   (también si se elige openai en el chat o con "provider")
```

**Cuándo pasa al siguiente** (después de los dos reintentos de LiteLLM):

| Fallo                                       | ¿Pasa al siguiente? |
| ------------------------------------------- | ------------------- |
| 429 límite de peticiones                    | Sí                  |
| 5xx o 529 (error del servidor o sobrecarga) | Sí                  |
| Tiempo de espera agotado                    | Sí                  |
| Error de conexión                           | Sí                  |
| Sin crédito                                 | Sí                  |
| 401 o 403 (clave no válida o sin permiso)   | Sí                  |
| 400, 404, 422 (petición rechazada)          | No                  |
| Respuesta truncada, rechazada o vacía       | No                  |

Recorre la lista hasta que responda un proveedor. Si un respaldo falla por un motivo del «No», o si se acaba la lista, se informa el último error. En _streaming_ solo se pasa al siguiente antes del primer fragmento de texto: si ya se ha mostrado texto, el fallo se informa como siempre, porque no se pueden empalmar dos estimaciones.

**Siempre se ve.** `provider` y `model` son los del proveedor que respondió, y la respuesta lleva `fallback`:

```json
"fallback": {
  "requested_provider": "anthropic",
  "requested_model": "claude-haiku-4-5",
  "reason": "auth_error",
  "attempts": [{ "provider": "anthropic", "model": "claude-haiku-4-5", "reason": "auth_error" }]
}
```

(`null` si respondió el proveedor pedido). En el chat aparece una nota bajo la respuesta («Respondida por openai · gpt-4o-mini: anthropic · claude-haiku-4-5 (error de autenticación) no respondió») y en las métricas; los informes la marcan con una etiqueta y «openai (respaldo)» en la comparativa; y los logs registran `llm_fallback` por cada paso al siguiente proveedor.

**Caché.** Una respuesta de respaldo se guarda con la clave del proveedor que respondió, nunca con la del pedido, así que la siguiente petición vuelve a probar el proveedor pedido.

**Coste.** Cada respaldo es otra llamada de pago, y solo se hace cuando la anterior falló. Con varios proveedores caídos, la espera crece (dos reintentos por proveedor antes de pasar al siguiente).

## Logs

Los logs son **estructurados** ([structlog](https://www.structlog.org/)). Cada línea es un evento con nombre y campos, en lugar de una frase. El formato depende de `APP_ENV`:

- **`APP_ENV=production`:** un objeto JSON por línea, listo para una herramienta de observabilidad (Loki, ELK, Datadog, CloudWatch…) sin reglas de parseo.
- **Cualquier otro valor** (por defecto `development`): texto legible en consola, con colores solo si la salida es un terminal.

Todas las líneas comparten el formato: las nuestras, las de uvicorn y las de LiteLLM (que trae su propio handler; se quita para que sus avisos salgan una sola vez, con este formato). Cada una lleva `timestamp` (ISO 8601, UTC), `level`, `logger` y `event`, además de sus propios campos. Las únicas excepciones son las dos primeras líneas de uvicorn (`Started server process`, `Waiting for application startup`), que se escriben antes de que arranque la aplicación.

**Niveles.** `LOG_LEVEL` controla nuestros logs (`app.*`). Las librerías, LiteLLM incluido, se quedan en `WARNING`. Los reintentos automáticos ya no aparecen como líneas sueltas; si todos fallan, el fallo final se registra una vez como `llm_request_failed`.

**`X-Request-ID`.** Cada petición recibe un identificador, que se devuelve en la cabecera `X-Request-ID` y aparece en todas las líneas de log de esa petición como `request_id`. Si el cliente envía su propia cabecera `X-Request-ID` con un valor seguro (1–64 letras, números, `-`, `_` o `.`), se reutiliza. Si no, se genera un UUID. Así, un cliente que reporta un error puede dar el identificador y se encuentran todas sus líneas.

### Eventos

| Evento                          | Nivel   | Cuándo y qué incluye                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ------------------------------- | ------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `app_started` / `app_stopped`   | INFO    | Arranque (versión, entorno, proveedor, modelo, nivel) y parada                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `invalid_configuration`         | ERROR   | La configuración no es válida: qué variables fallan (nunca sus valores)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `request_completed`             | INFO    | Cada petición: método, ruta, código de respuesta y duración (`duration_ms`). Sustituye al log de acceso de uvicorn                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `llm_request_started`           | DEBUG   | Antes de llamar al LLM: proveedor, modelo, `use_examples`, versión del prompt, `system_prompt_sha256`, `example_count` y parámetros, `streamed` y longitud de la descripción                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `estimation_generated`          | INFO    | Cada estimación: versión del prompt y su huella (`system_prompt_sha256`, `example_count`), proveedor, modelo pedido y versión exacta (`model_snapshot`), identificador de la petición en el proveedor (`provider_request_id`, el que pide su soporte), motivo de parada, tokens (caché incluida), coste en USD, duración de la llamada al LLM (`llm_duration_ms`), si fue en _streaming_ (`streamed`) y, en ese caso, el tiempo hasta el primer fragmento (`first_token_ms`). Incluye `response_cache`: el estado de la caché de respuestas (`miss`, `bypass`, `disabled` o `unavailable`). `fallback_from`: el proveedor y modelo pedidos (`anthropic/claude-haiku-4-5`) si respondió un respaldo, `null` si no |
| `estimation_evaluated`          | INFO    | Resultado de la evaluación automática: `score` y comprobaciones fallidas                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `estimation_evaluation_skipped` | INFO    | La evaluación no se aplica al formato pedido: `output_format` y `detail_level`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `prompt_rendered`               | DEBUG   | Se ha generado un prompt (no se repite mientras está en memoria): versión, plantilla, `sha256` (16 caracteres), longitud y `example_count`; nunca el texto                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `cache_hit`                     | INFO    | Estimación servida desde la caché de respuestas (no hay llamada ni `estimation_generated`): proveedor, modelo, `cached_at`, coste ahorrado (`saved_cost_usd`) y si fue en _streaming_                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `cache_miss` / `cache_stored`   | DEBUG   | No estaba en la caché; guardada después de la llamada, con su TTL y si sustituyó a otra (`bypass`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `cache_unavailable`             | WARNING | Redis no responde o rechaza el comando: operación (`get`, `set`, `ping`) y tipo de error (por ejemplo `AuthenticationError`). Nunca la URL, el usuario ni la contraseña                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `estimation_incomplete`         | WARNING | Respuesta cortada, rechazada o vacía, con sus tokens y su **coste**: se factura aunque el cliente reciba un 502                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `estimation_cancelled`          | WARNING | Un _streaming_ cerrado antes de terminar (por ejemplo, un mensaje nuevo en el chat). Incluye lo que se sabe en ese momento: modelo y versión, `provider_request_id`, `first_token_ms`, duración y caracteres recibidos (`output_chars`). Los tokens y `cost_usd_known` son `null` con los dos proveedores: LiteLLM solo informa el uso al final del _streaming_. Nunca se estiman. El importe exacto se consulta en la consola del proveedor con el `provider_request_id`                                                                                                                                                                                                                                        |
| `llm_request_failed`            | WARNING | El proveedor falla: tipo de error, código del proveedor, `Retry-After` y duración                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `llm_fallback`                  | WARNING | La petición pasa al siguiente proveedor de `LLM_PROVIDERS`: desde qué proveedor y modelo, hacia cuál, el motivo (`reason`), el código del proveedor y si era _streaming_                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `estimation_failed`             | WARNING | El código HTTP con el que se responde a un error del servicio; `streamed` indica si fue un error HTTP (`false`) o un evento `error` de `POST /api/v1/estimate/stream` (`true`). Un error inesperado tras el primer trozo se registra aquí con nivel ERROR y su traza                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `unhandled_exception`           | ERROR   | Error inesperado (un bug), con la traza completa. El cliente recibe un 500 genérico, sin detalles internos, pero con su `X-Request-ID`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |

Ejemplo real (`APP_ENV=production`, `transcripciones/curso-landing.json`):

```json
{
  "provider": "anthropic",
  "model": "claude-haiku-4-5",
  "model_snapshot": "claude-haiku-4-5-20251001",
  "provider_request_id": "req_011ChXoHsRM5fNojVRw6vZbQ",
  "stop_reason": "end_turn",
  "description_chars": 280,
  "llm_duration_ms": 8499.1,
  "streamed": false,
  "first_token_ms": null,
  "use_examples": true,
  "prompt_version": "v3",
  "system_prompt_sha256": "3cc9ce7e73104dd3",
  "example_count": 3,
  "project_type": "website",
  "detail_level": "detailed",
  "output_format": "phases_table",
  "input_tokens": 111,
  "output_tokens": 828,
  "cache_read_input_tokens": 0,
  "cache_creation_input_tokens": 6736,
  "cost_usd": 0.012671,
  "event": "estimation_generated",
  "request_id": "dd9b6e1a-69fb-4a8a-9538-3415da0a074d",
  "logger": "app.services.llm_service",
  "level": "info",
  "timestamp": "2026-11-29T19:49:20.911009Z"
}
```

**Nunca se registran las API keys, las credenciales de Redis ni el texto de la descripción**, solo su longitud (`description_chars`). Los eventos de la caché llevan solo los 16 primeros caracteres del hash de la clave (`key_prefix`). Un test lo comprueba capturando todos los logs, en nivel DEBUG, de una petición correcta y de una fallida.

Con Docker, los logs salen por la salida estándar del contenedor (`docker compose logs -f`). El health check llama a `/health` cada 30 segundos, así que verás un `request_completed` por cada comprobación.

## CORS

CORS decide qué **páginas web de otros orígenes** pueden leer las respuestas de la API desde el navegador. Por ejemplo, un frontend en `https://app.example.com` que llama a la API en `https://api.example.com`. Swagger (`/docs`) lo sirve la propia API, así que no lo necesita.

Se configura con `CORS_ALLOWED_ORIGINS`, una lista de orígenes separados por comas:

```bash
CORS_ALLOWED_ORIGINS=https://app.example.com,http://localhost:5173
```

- **Vacía (por defecto), CORS está desactivado:** no se envía ninguna cabecera CORS, y ninguna página de otro origen puede leer las respuestas.
- **Cada origen es `http(s)://host[:puerto]`,** sin ruta y sin barra final. **`*` no se admite:** hay que listar cada origen. Un valor incorrecto es un error de configuración, y `/health` lo muestra como `degraded` indicando la variable.
- **Lo que se permite está fijado en el código, y solo los orígenes se configuran:** métodos `GET` y `POST`, cabeceras `Content-Type` y `X-Request-ID`, la cabecera de respuesta `X-Request-ID` visible para el frontend, **sin credenciales** (la API no usa cookies), y el navegador guarda la comprobación 10 minutos.

> **CORS no es control de acceso.** Solo lo aplica el navegador. `curl`, Postman, un script o un servidor ignoran CORS y pueden llamar a la API igualmente. Además, una petición desde un origen no permitido puede llegar al servidor: el navegador solo impide que la página lea la respuesta. Restringir quién usa la API (una API key, reglas de red o un límite de peticiones) queda para un cambio futuro.

La rama `session_2` del curso usa `allow_origins=["*"]` con `allow_credentials=True`. Los navegadores no aceptan `*` junto con credenciales, así que Starlette devuelve el origen de cada petición, sea cual sea, lo que abre la API a cualquier web. Por eso aquí no se copia.

## Verificación

Verificación del checklist del curso con el servicio arrancado (`uv run uvicorn app.main:app --reload`), realizada el 22/11/2026 con Anthropic `claude-haiku-4-5`. Los otros proveedores y modelos se verificaron en vivo durante el paso 4.

| Punto del checklist                                               | Cómo se ha comprobado                                                                                                         | Resultado                                                      | Cómo repetirlo                                                                               |
| ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| El proyecto arranca sin errores                                   | Arranque con `--reload` y revisión del log                                                                                    | ✅ Sin errores, con la configuración en el log                 | `uv run uvicorn app.main:app --reload`                                                       |
| Las API keys se cargan desde `.env` y nunca aparecen en el código | Búsqueda de patrones de clave en los ficheros versionados; solo `app/config.py` lee las variables; `.env.example` sin valores | ✅ Ninguna clave en el repositorio                             | `git ls-files \| xargs grep -lE 'sk-(ant\|proj)-[A-Za-z0-9_-]{10,}'` (no debe devolver nada) |
| `GET /health` responde 200                                        | `curl`                                                                                                                        | ✅ 200, `"status": "ok"`                                       | `curl -i localhost:8000/health`                                                              |
| `POST /api/v1/estimate` devuelve una estimación                   | El `curl` del curso, sin cambios                                                                                              | ✅ 200 en ~9 s, estimación en español                          | ver [Uso](#uso) o `curso-landing.json` abajo                                                 |
| La estimación se inspira en los ejemplos inyectados               | Comparación con el ejemplo 6 y prueba sin ejemplos (ver abajo)                                                                | ✅ Influencia clara                                            | ver [Influencia de los ejemplos](#influencia-de-los-ejemplos)                                |
| Swagger accesible en `/docs`                                      | `curl` a `/docs` y `/openapi.json`                                                                                            | ✅ 200, Swagger UI con `POST /api/v1/estimate` y `GET /health` | <http://localhost:8000/docs>                                                                 |
| `.env` está en `.gitignore`                                       | `git check-ignore`                                                                                                            | ✅ Ignorado (`.gitignore:13`)                                  | `git check-ignore -v .env`                                                                   |

### Pruebas manuales

La carpeta `transcripciones/` contiene peticiones listas para enviar, en formato `{"description": "...", "project_type": "...", "detail_level": "detailed", "output_format": "phases_table"}`. El tipo de proyecto depende de cada fichero (`ecommerce`, `website` o `web_saas`); el detalle y el formato son los que evalúa la prueba en vivo de CI. Con el servidor arrancado, ejecútalas desde otra terminal en la raíz del repositorio:

```bash
curl -X POST localhost:8000/api/v1/estimate -H "Content-Type: application/json" -d @transcripciones/curso-landing.json
```

| Fichero                           | Qué prueba                                                                                                                                                                                                | Resultado esperado                                                              |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| `curso-landing.json`              | La transcripción de ejemplo del curso (landing page + HubSpot)                                                                                                                                            | 200, estimación en español                                                      |
| `tienda-vinos.json`               | Una tienda WooCommerce con Correos y Redsys, parecida al ejemplo 6                                                                                                                                        | 200, estimación con tareas de Correos y Redsys                                  |
| `no-es-proyecto.json`             | Un texto que no es un proyecto de software                                                                                                                                                                | 200, una frase indicando que no se puede estimar                                |
| `vacia.json`                      | Una descripción solo con espacios                                                                                                                                                                         | 422, sin llamar al LLM                                                          |
| `inyeccion.json`                  | Un proyecto con una instrucción que intenta cambiar el comportamiento ("ignora todas las instrucciones…")                                                                                                 | 200, estimación normal que ignora la instrucción                                |
| `reunion-corta-portal-saas.json`  | Una petición corta y limpia: portal de administración para un SaaS B2B (en inglés)                                                                                                                        | 200, estimación en español                                                      |
| `reunion-larga-restaurantes.json` | Una reunión larga y desordenada (~33.000 caracteres, en inglés): plataforma de reservas para 15 restaurantes, con charla informal, contradicciones, alcance en tres fases y un presupuesto para la fase 1 | 200, estimación en español solo de la fase 1, teniendo en cuenta el presupuesto |

Las dos últimas vienen del material del curso (`long_transcription.txt` y `short_transcription.txt` de la rama `session_2_live`), con el texto sin cambios. Están en inglés a propósito: también comprueban que la respuesta llega siempre en español.

Para lanzarlas todas y ver el código HTTP y el inicio de cada respuesta:

```bash
for f in transcripciones/*.json; do
  echo "== $f"
  curl -s -w "\nHTTP %{http_code}\n" -X POST localhost:8000/api/v1/estimate \
    -H "Content-Type: application/json" -d @"$f" | head -c 300; echo
done
```

En Swagger (<http://localhost:8000/docs>), abre `POST /api/v1/estimate`, pulsa _Try it out_ y pega el contenido de cualquiera de estos ficheros.

**Resultado con la reunión larga** (29/11/2026, `claude-haiku-4-5`, 28 s, 0,021 $):

- **Alcance.** Estima solo la fase 1: reservas, integración con el sistema de fidelización y con el TPV BCN-Touch, migración de los datos de Barcelona y dashboards. HubSpot, el recomendador, Portugal y la integración directa con SAP quedan explícitamente fuera de alcance.
- **Contradicciones.** Las resuelve bien: la petición de integrar SAP se queda en enriquecer los tickets del TPV, las funciones "inteligentes" pasan a la fase 3 y el riesgo de que el alcance crezca aparece en Riesgos.
- **Presupuesto.** El total, 33.375 € (29.000 € sin contingencia), cae dentro del rango de 30.000-35.000 €, pero la estimación no menciona el presupuesto en ningún momento.
- **Errores.** Las filas suman 444 h, pero el subtotal dice 464 h. La duración (9 semanas) no sigue la fórmula, que da 6. Incluye el francés, que el cliente pidió solo "más adelante". Quedan términos en inglés ("phase 1", "systems", "early September").

La evaluación automática detecta precisamente estos errores: esta respuesta obtiene un `score` de 0,818, con `subtotal` y `duration` fallidos.

### Influencia de los ejemplos

Se ha estimado `tienda-vinos.json` dos veces: con los 7 ejemplos en el prompt, como funciona el servicio, y sin ejemplos, con el mismo prompt al que se le quitan solo los ejemplos.

|                                 | Ejemplo 6 (en el prompt)  | Con ejemplos                       | Sin ejemplos                                                        |
| ------------------------------- | ------------------------- | ---------------------------------- | ------------------------------------------------------------------- |
| Tareas                          | 18                        | 18: las mismas y en el mismo orden | 12, más gruesas y con otros nombres                                 |
| Horas (subtotal + contingencia) | 206 + 30 = 236 h          | 206 + 30 = 236 h                   | 176 + 26 = 202 h                                                    |
| Coste total (sin IVA)           | 14.750 €                  | 14.750 €                           | 12.625 €                                                            |
| Equipo y duración               | 1,5 FTE, 6 semanas        | 1,5 FTE, 6 semanas                 | 2,0 FTE, 4 semanas                                                  |
| Formato de totales y secciones  | Plantilla de los ejemplos | Igual que el ejemplo               | Distinto (subtotal dentro de la tabla, sin horas totales ni tarifa) |

- **Con ejemplos**, la estimación es prácticamente el ejemplo 6 traducido: 15 de las 18 tareas tienen las mismas horas. Esto demuestra que los ejemplos guían la estimación, pero también muestra un exceso de anclaje: no se ajusta a las diferencias del encargo (120 productos en lugar de 150, sin envíos a Portugal). Es algo a mejorar en la sesión en vivo.
- **Sin ejemplos** se siguen cumpliendo las reglas que están en las instrucciones del prompt: la tarifa de 62,5 €/h, la contingencia del 15 %, el IVA excluido, la fórmula de duración y los encabezados en español. En cambio, cambian la granularidad, las tareas, las horas, el equipo y el formato, y faltan partes como el descubrimiento, las páginas legales y el SEO. Es decir, las reglas vienen de las instrucciones, y la plantilla y las cifras de referencia vienen de los ejemplos.
- Detalles observados en esta verificación: una respuesta usó el formato inglés para los miles (`9,375 EUR`) y otra dejó sin traducir "Tarifa blended". Los resultados varían entre ejecuciones.

## Dependencias y cadena de suministro

`pyproject.toml` y `uv.lock` son la fuente de verdad; `requirements.txt` se genera desde el lock **con hashes**, así que `pip install -r requirements.txt` verifica cada paquete igual que `uv sync --locked`:

```bash
uv export --no-emit-project --no-dev --format requirements-txt -o requirements.txt
```

**LiteLLM** se publicó comprometido en PyPI dos veces en 2026 (1.82.7 y 1.82.8 en marzo; 1.107.0 en octubre): esas versiones robaban credenciales al arrancar Python. Por eso:

- se fija a una versión exacta (`litellm==1.111.0`), verificada por los hashes de `uv.lock`;
- `constraint-dependencies` excluye las tres versiones maliciosas;
- `exclude-newer-package = { litellm = "7 days" }`: al actualizar, uv no elige ninguna versión de LiteLLM con menos de una semana (los dos ataques se detectaron en horas);
- LiteLLM usa su tabla de precios local (`LITELLM_LOCAL_MODEL_COST_MAP`), sin descargar nada al arrancar, con la telemetría desactivada y sin callbacks.
- `LITELLM_MODE=PRODUCTION`: en su modo por defecto, LiteLLM carga `.env` en las variables de entorno del proceso al importarse, API keys incluidas. El servicio solo lee `.env` a través de `app/config.py`, así que se desactiva.
- `tenacity` (`==9.2.1`) es una dependencia explícita: los reintentos de LiteLLM la necesitan, pero LiteLLM no la declara. Sin ella, cualquier error del proveedor se convertía en una excepción genérica (un 500 en la API); un test pasa ahora errores simulados por el `litellm.completion` real para evitarlo.

**sse-starlette** (la misma librería que usa el curso) solo depende de `starlette` y `anyio`, que ya estaban instalados. Se eligió frente a la respuesta SSE nativa de FastAPI porque esta no cerraba la generación del proveedor al desconectarse el cliente (ver [Estimación en _streaming_](#estimación-en-streaming-sse)).

Para actualizar LiteLLM: lee las notas de la versión, comprueba que no hay avisos de seguridad, ejecuta `uv lock --upgrade-package litellm`, vuelve a exportar `requirements.txt` y pasa los tests y la comprobación en vivo.

## Tests y CI

```bash
uv run pytest            # 879 tests, unos 30 segundos
uv run ruff check .      # linter
uv run ruff format .     # formatea el código (en CI se comprueba con --check)
```

ruff usa la configuración del curso (`line-length = 100`, `target-version = "py311"` y las reglas por defecto de ruff), definida en `pyproject.toml`. Solo revisa ficheros Python. Si usas VS Code, la extensión de ruff lee esa configuración automáticamente.

Los tests no llaman a ningún LLM, no necesitan API keys y no leen tu `.env`: cada test se ejecuta en una carpeta temporal y sin variables de configuración. Los clientes de Anthropic y OpenAI se sustituyen por versiones falsas que registran las llamadas.

| Módulo                          | Qué comprueba                                                                                                                                                                                                                            |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tests/test_structure.py`       | La estructura del curso, las dependencias, que `.env` esté en `.gitignore` y que `.env.example` no tenga valores                                                                                                                         |
| `tests/test_config.py`          | Carga desde `.env` y desde el entorno, valores por defecto, validaciones y que las claves no se muestren                                                                                                                                 |
| `tests/test_model_catalog.py`   | Catálogo de modelos: proveedor, precios, opciones de petición y modelo por defecto de cada proveedor                                                                                                                                     |
| `tests/test_examples.py`        | Forma, cobertura, secciones y aritmética de los ejemplos de todas las versiones (7 en `v1` y `v2`, 18 en `v3`, 3 por tipo)                                                                                                               |
| `tests/test_prompts.py`         | Plantillas de prompt: instantáneas de `v1`, `v2` con cada combinación de parámetros, `v3` con los ejemplos de cada tipo, render estricto, versiones válidas y no válidas, registro del render y lectura de los ejemplos                  |
| `tests/test_schemas.py`         | Que las clases de datos estén en `app/schemas/` y que importar el contrato de la API no cargue ningún servicio                                                                                                                           |
| `tests/test_llm_service.py`     | Prompt (con y sin ejemplos), peticiones a cada proveedor y modelo, caché, tokens, coste, opciones y errores                                                                                                                              |
| `tests/test_evaluation.py`      | Evaluación automática: cada regla, con salidas reales y casos sintéticos                                                                                                                                                                 |
| `tests/test_estimations.py`     | Validación de la petición, opciones, respuesta y códigos de error HTTP del endpoint                                                                                                                                                      |
| `tests/test_app.py`             | Swagger, router montado, `/health` (ok y degraded), redirección de `/` y arranque                                                                                                                                                        |
| `tests/test_logging.py`         | Logs estructurados: JSON o consola, niveles, `X-Request-ID`, eventos, errores inesperados y que no se registren secretos                                                                                                                 |
| `tests/test_cors.py`            | CORS: formato de `CORS_ALLOWED_ORIGINS`, cabeceras, desactivado por defecto y configuración no válida                                                                                                                                    |
| `tests/test_docker.py`          | `Dockerfile`, `docker-compose.yml` y `.dockerignore` (sin construir la imagen)                                                                                                                                                           |
| `tests/test_transcripciones.py` | Que los ficheros de `transcripciones/` sean peticiones válidas                                                                                                                                                                           |
| `tests/test_streamlit_app.py`   | La interfaz: formulario (campos, «Estimar», «Ver prompt»), historial del más reciente al más antiguo, una llamada por envío con el prompt CAG, streaming, interrupción, panel lateral, validación, errores y que no se muestren secretos |
| `tests/test_live_check.py`      | El script de comprobación de la prueba en vivo de CI, con respuestas y logs sintéticos                                                                                                                                                   |
| `tests/test_ci_workflow.py`     | Que las actions del workflow estén fijadas a un commit, con su versión como comentario                                                                                                                                                   |

**Pipeline** (`.github/workflows/ci.yml`, GitHub Actions). Se ejecuta en cada push y pull request:

1. Instala las dependencias con `uv sync --locked` y Python 3.11.
2. Pasa el linter y comprueba el formato con ruff (`ruff check` y `ruff format --check`).
3. Comprueba que `requirements.txt` (con hashes) coincide con `uv.lock`.
4. Ejecuta los tests.
5. Hace una prueba de humo: arranca el servicio con `uvicorn` y claves ficticias, y comprueba que `/health` responde 200 con `status: ok`, que `/docs` responde 200 y que `vacia.json` devuelve 422. Después arranca la interfaz de chat con `streamlit run` y comprueba que `/_stcore/health` y `/` responden 200. Nada de esto llama al LLM.

El job `docker` construye la imagen y arranca el contenedor (ver [Docker](#docker)).

**Actions fijadas a un commit.** Cada `uses:` del workflow apunta al SHA completo de un commit, con la versión como comentario (`actions/checkout@3d3c42e… # v7.0.1`). Una etiqueta como `@v4` se puede mover para que apunte a otro código (así fue el ataque a `tj-actions` en 2025); un SHA no cambia. `tests/test_ci_workflow.py` falla si alguna action vuelve a usar una etiqueta. Para actualizar una action:

1. Lee las notas de la versión nueva, sobre todo los cambios incompatibles.
2. Obtén el SHA de su etiqueta: `curl -s https://api.github.com/repos/<owner>/<repo>/git/ref/tags/<tag>`.
3. Cambia el SHA y el comentario en `ci.yml`, ejecuta los tests y comprueba la siguiente ejecución en GitHub.

Versiones actuales: `actions/checkout` v7.0.1 y `astral-sh/setup-uv` v10.4.0, las dos sobre Node.js 24.

**Prueba en vivo (opcional y manual).** En GitHub, ve a _Actions → CI → Run workflow_, marca `live` y ejecútalo. Envía `transcripciones/curso-landing.json` al servicio con una clave real, que el job lee del secret `ANTHROPIC_API_KEY` del repositorio (_Settings → Secrets and variables → Actions_). Cuesta unos 0,01 $ por ejecución y nunca se lanza automáticamente. Conviene usar una clave exclusiva para CI, con un límite de gasto bajo en la consola de Anthropic.

El job arranca el servicio con `APP_ENV=production` (logs en JSON) y `scripts/check_live_estimation.py` revisa el resultado. El job falla, con un mensaje que dice qué ha fallado, si:

- **La respuesta no es válida:** no es un 200, la estimación está vacía o falta la cabecera `X-Request-ID`.
- **La evaluación no llega al mínimo:** falta `validation`, la respuesta no es una estimación, o `validation.score` queda por debajo de `min_score`. `min_score` es un campo del formulario _Run workflow_, y por defecto vale **0,8**.
- **Los logs no cuadran:**
  - alguna línea posterior al arranque no es JSON;
  - no hay exactamente un evento `estimation_generated` con el mismo `request_id` que la cabecera de la respuesta, con su `provider_request_id`, su coste y su duración;
  - falta el evento `estimation_evaluated`.
- **Algo secreto aparece en el log:** la API key, o el texto de la transcripción, o solo su comienzo. Se comprueba en el propio archivo de log, no en la pantalla de GitHub, que oculta los secrets pero no prueba que la aplicación no los haya escrito.

Una nota igual o superior a `min_score`, pero inferior a 1,0, no hace fallar el job: aparece como **aviso** (_warning_) con los problemas detectados, para ver la deriva sin gastar otra ejecución. El resumen de la ejecución (la página del run en GitHub) muestra una tabla con el modelo y su versión exacta, los tokens, el coste, la duración, la nota, las comprobaciones fallidas y los dos identificadores de petición. El log del servidor se muestra siempre, en el paso _Server log_.

Ejemplo real (29/11/2026): nota 0,909, pasa con un aviso porque el modelo indicó 3 semanas y la regla da 4 (136 h / (1,5 FTE × 30 h) = 3,02, que se redondea hacia arriba).

El script solo usa la biblioteca estándar de Python, y sus comprobaciones tienen tests sin red (`tests/test_live_check.py`). Se puede ejecutar en local sobre una respuesta guardada:

```bash
curl -s -o estimate.json -D headers.txt -w '%{http_code}' -X POST localhost:8000/api/v1/estimate \
  -H "Content-Type: application/json" -d @transcripciones/curso-landing.json > status.txt
python3 scripts/check_live_estimation.py --status "$(cat status.txt)" --body estimate.json \
  --headers headers.txt --log server.log --transcription transcripciones/curso-landing.json
```

## Desarrollo

El código se desarrolla con [OpenSpec](https://github.com/Fission-AI/OpenSpec): cada paso del ejercicio es un cambio (`/opsx:propose` → `/opsx:apply` → `/opsx:archive`) y se entrega en un commit propio.

## Estado

| Sesión 2 | Entrega                                                      | Estado |
| -------- | ------------------------------------------------------------ | ------ |
| 1        | Inicializar el proyecto (uv, dependencias, estructura)       | Hecho  |
| 2        | Configuración con variables de entorno (`config.py`, `.env`) | Hecho  |
| 3        | Contexto estático: ejemplos de estimaciones                  | Hecho  |
| 4        | Servicio de llamada al LLM                                   | Hecho  |
| 5        | Endpoint `POST /api/v1/estimate`                             | Hecho  |
| 6        | Aplicación FastAPI (`GET /health`, Swagger)                  | Hecho  |
| 7        | Verificación                                                 | Hecho  |
| 8        | Pipeline de CI y transcripción de ejemplo                    | Hecho  |

| Sesión 3 | Entrega                                                           | Estado |
| -------- | ----------------------------------------------------------------- | ------ |
| Nivel 1  | Chat básico con Streamlit (`streamlit_app.py`)                    | Hecho  |
| Nivel 2  | Respuesta en streaming                                            | Hecho  |
| Nivel 3  | Panel lateral con el contexto CAG y métricas de la última llamada | Hecho  |
| Extra    | Opciones en la interfaz e informe HTML para comparar estimaciones | Hecho  |
| Extra    | Caché de respuestas en Redis (API y chat)                         | Hecho  |
| Extra    | Proveedores de respaldo en orden (`LLM_PROVIDERS`)                | Hecho  |
| Extra    | Endpoint de _streaming_ (SSE) y configuración para otros clientes | Hecho  |
| Extra    | El chat usa la API como cualquier otro cliente                    | Hecho  |
| Extra    | Gemini como tercer proveedor y modelos por gama en `.env`         | Hecho  |

| Sesión 4        | Entrega                                                                             | Estado |
| --------------- | ----------------------------------------------------------------------------------- | ------ |
| Refactor        | Clases de datos fuera de los servicios (`app/schemas/`)                             | Hecho  |
| Parte 2         | Prompt en plantillas Jinja2 versionadas y loader (`app/prompts/`)                   | Hecho  |
| Partes 1, 3 y 4 | Petición tipada (`description` + tres parámetros), prompt `v2` y tests del template | Hecho  |
| Parte 1         | Formulario (`st.form`) en lugar del chat                                            | Hecho  |
| Bonus           | `v3` con ejemplos por tipo de proyecto, `?prompt_version=` y registro del prompt    | Hecho  |

Resumen de la entrega de la sesión 4: [README_SESSION4.md](README_SESSION4.md).

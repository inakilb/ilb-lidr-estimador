# Design

## Context

The system prompt is built in `app/services/llm_service.py` from string constants: `INTRO_WITH_EXAMPLES` / `INTRO_WITHOUT_EXAMPLES`, `INSTRUCTIONS` (rules, output format, missing information, transcription handling) with a `[[EXAMPLES_LANGUAGE_NOTE]]` marker replaced at run time, and the examples formatted with an f-string from `ESTIMATION_EXAMPLES` (`app/context/examples.py`). `build_system_prompt(use_examples)` (cached with `lru_cache`) and `build_user_message(transcription)` are used by `_call_kwargs()`, by the response cache key (`_request_cache_key()`, a SHA-256 of the system prompt, the user message, provider, model and options), by `GET /api/v1/context`, and by many tests. `GET /api/v1/context` also returns `ESTIMATION_EXAMPLES` as a list, which the chat sidebar shows one per expander, and `tests/test_examples.py` checks the dataset's structure and arithmetic.

Session 4 (brief parts 2 and 4, class content 2) moves the prompt to versioned Jinja2 templates under `app/prompts/<use_case>/<version>/` rendered by `loader.py`, with the few-shot examples in `examples.j2`. The course's session 4 deletes `app/context/examples.py`. This change is the first prompt change of session 4; the typed request (`project_type`, `detail_level`, `output_format`), the form and the prompt version selection come later and will add conditional blocks and new versions.

It is applied after `extract-service-models`, so `app/schemas/` no longer imports the services and the loader can import `EstimationRequest`.

## Goals / Non-Goals

**Goals:**

- The prompt text and the examples live in `.j2` files; Python only renders them.
- The examples are versioned with the prompt: another version can carry other examples.
- `v1` renders exactly the current prompts (byte for byte), proven by snapshots taken before the refactor.
- The loader API the brief asks for (`render_estimation_prompt(request, version="v1") -> (system, user)`) and strict rendering (`StrictUndefined`).
- Versions validated so a later `?prompt_version=` parameter cannot read files outside `app/prompts/`.

**Non-Goals:**

- No prompt or example content change, no new request fields, no `prompt_version` in the response (next changes).
- No `v2`, no version selection per request, no render log with a hash (the brief's bonus, a later change).
- No change to the provider calls, prompt caching, response cache, streaming, the API responses or the chat.

## Decisions

### Layout of the course

`app/prompts/__init__.py`, `app/prompts/loader.py`, `app/prompts/estimation/v1/{system.j2,user.j2,examples.j2}`, with `system.j2` including `estimation/v1/examples.j2`. It is the layout of the brief, the class content and the course branch, which the teaching assistant checks. Alternative: templates under `app/services/` or a single template per message: rejected, it would not match the course.

### Examples as plain text in examples.j2, app/context deleted

`examples.j2` holds the `<examples>` block exactly as the system prompt contains it today: `<example index="N">` with `<meeting_summary>` and `<estimation>`, written once from the current `ESTIMATION_EXAMPLES` by running the current formatting code, so the bytes do not change. It has no Jinja statements or expressions. `app/context/` (package and `examples.py`) is deleted, as the course does in session 4, and the user chose it so the examples are versioned with the prompt.

Alternatives:

- Keep `ESTIMATION_EXAMPLES` in Python and loop over it in `examples.j2`: rejected by the user; the examples are part of the prompt artifact and will change per version.
- Keep `app/context/examples.py` as a thin accessor that parses the template: rejected by the user; one more module for no extra behaviour.
- Examples as Jinja data (`{% set examples = [...] %}`) in the template: unreadable with long Markdown, and every value would need escaping.

This departs from the session 2 layout (`app/context/examples.py`) that the specs and CLAUDE.md list; the layout requirements are updated to the session 4 layout instead.

### Examples read back with load_examples()

Some consumers need the examples as a list, not as prompt text: `GET /api/v1/context` (and through it the chat sidebar, one example per expander) and the dataset tests (structure, coverage, arithmetic, duration). `load_examples(version)` renders the version's `examples.j2` and parses it with a regular expression into `EstimationExample(meeting_summary, estimation)` entries, checking that the indexes run 1, 2, 3, ... and that every `<example` block was read; otherwise it raises an error naming the version. It is cached per version.

`EstimationExample` is a frozen data class in a new `app/schemas/prompts.py`, following the project rule that data classes live in `app/schemas/`. The `/context` response keeps its Pydantic `ExampleEntry` and is built from it.

Why parsing is safe here: the format is fixed and produced by us; the parser fails loudly on anything unexpected, and a test checks that the number of `<example ` blocks equals the number of parsed entries, so an estimation containing a tag cannot be silently split.

### Byte-identical v1, proven by snapshots

Before touching the code, the three current texts (system with examples, system without examples, user message for a fixed sample transcription) are written to `tests/fixtures/prompts/v1/` by running the current `build_system_prompt()` / `build_user_message()`. The new tests compare the rendered templates with those files.

Why: the response cache key hashes the prompt text, and Anthropic/OpenAI/Gemini cache the prompt prefix; an identical text keeps both caches valid, so the refactor has no cost and no visible behaviour change. The snapshots then stay as regression tests: any later edit of `v1` shows as a snapshot diff, which is the signal to create `v2` instead. Alternative: assert only that key phrases are present: rejected, it cannot prove "no change".

`.gitattributes` already forces LF, so the templates cannot gain CR bytes on another platform.

### Loader API

```python
DEFAULT_PROMPT_VERSION = "v1"

def render_system_prompt(use_examples: bool = True, version: str = DEFAULT_PROMPT_VERSION) -> str
def render_user_message(transcription: str, version: str = DEFAULT_PROMPT_VERSION) -> str
def render_estimation_prompt(request: EstimationRequest, version: str = DEFAULT_PROMPT_VERSION) -> tuple[str, str]
def load_examples(version: str = DEFAULT_PROMPT_VERSION) -> list[EstimationExample]
```

`render_estimation_prompt()` is the brief's entry point and takes the real `EstimationRequest` (possible after `extract-service-models`). The service keeps calling one function per message because its call sites (`_call_kwargs()`, the cache key, `/context`) need the texts separately and do not have a request object.

The empty-transcription check (`ValueError`) moves from `build_user_message()` to `render_user_message()`, before rendering; `.strip()` of the transcription stays in Python and the template receives the stripped text.

### Jinja2 environment

One module-level `Environment(loader=FileSystemLoader(app/prompts), undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True, autoescape=False, keep_trailing_newline=False)`.

- `StrictUndefined`: a missing variable raises instead of rendering an empty string (a silently broken prompt).
- `trim_blocks` / `lstrip_blocks`: `{% %}` lines leave no stray blank lines or indentation.
- `autoescape=False`: the output is a prompt, not HTML. Escaping would turn the examples' Markdown and the transcription's `<`, `&` into entities and change the bytes.
- `keep_trailing_newline=False`: the current prompts have no trailing newline.

Jinja2 caches compiled templates in the environment; `build_system_prompt()` keeps its `lru_cache` so a request renders nothing new.

### Version names validated

`version` must match `^v[1-9][0-9]*$` and the folder `app/prompts/estimation/<version>/` must exist; otherwise `UnknownPromptVersionError` (a `ValueError`) naming the version is raised before any template is loaded. Jinja2's `FileSystemLoader` already refuses `..` paths, but validating the name first gives a clear error and keeps the rule explicit for the later `?prompt_version=` parameter. Alternative: a hard-coded tuple of versions: rejected, adding `v2` would then need a code change besides the folder.

### Delimiters

The templates keep the current XML tags (`<rules>`, `<output_format>`, `<examples>`, `<transcription>`): the default provider is Anthropic, which recommends XML tags, and changing them would break the byte identity. The class content's Markdown alternative is a candidate for a future version.

### Service delegates, constants removed

`build_system_prompt()` (still `lru_cache`d) returns `render_system_prompt(use_examples)` and `build_user_message()` returns `render_user_message(transcription)`. `INTRO_WITH_EXAMPLES`, `INTRO_WITHOUT_EXAMPLES`, `INSTRUCTIONS`, `EXAMPLES_LANGUAGE_MARKER` and `EXAMPLES_LANGUAGE_NOTE` are deleted, and the service no longer imports any examples. Keeping the two function names means `_call_kwargs()`, the cache key, `GET /api/v1/context` and most tests do not change. Tests that patched `INSTRUCTIONS` (to show that a different prompt changes the cache key) patch the loader instead.

### Dependency

`jinja2` is already installed (LiteLLM and Streamlit depend on it) but is declared now as a direct runtime dependency (`uv add jinja2`), because the API imports it: relying on a transitive dependency could break the Docker image if LiteLLM dropped it. `requirements.txt` is re-exported.

## Risks / Trade-offs

- [Whitespace drift between the f-string and the template] → snapshot tests compare full texts; `trim_blocks`/`lstrip_blocks` and explicit newlines in the templates.
- [Long lines in the templates: the Python constants used `\` continuations, the templates have one line per paragraph] → accepted; the bytes sent to the LLM must not change, and the `.j2` files are not linted by ruff.
- [Editing `v1` later silently changes cache keys] → the snapshot tests fail first; the rule is to create a new version instead.
- [Editing the examples in a text file loses the Python structure] → `load_examples()` validates the structure, and the existing dataset tests (sections, arithmetic, duration, coverage) now run on the parsed template, so a broken edit fails the suite.
- [A template error only shows at render time] → tests render every variant of every version; `StrictUndefined` makes mistakes loud.
- [Departure from the session 2 layout] → it follows the course's session 4 layout; specs, the structure test and CLAUDE.md are updated together.
- [Docker image without the templates] → they live under `app/`, which the Dockerfile copies and `.dockerignore` does not exclude; the image build and one render inside the container are checked.

## Migration Plan

Pure refactor, no data migration. Response cache entries stay valid because the prompt text is unchanged: a transcription cached before the change is a hit after it. Rollback is reverting the commit.

## Open Questions

None. The next change (`add-typed-estimation-request`) decides the renaming of `transcription` to `description` and the conditional blocks per `output_format` and `detail_level`.

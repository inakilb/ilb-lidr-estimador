"""Jinja2 loader for the versioned prompt templates (session 4).

The prompts are software artifacts kept apart from the code: `app/prompts/<use_case>/<version>/`
holds one template per message. For the estimation use case:

    estimation/<version>/system.j2    role, rules, output format, handling of the user text
    estimation/<version>/examples.j2  the CAG examples, plain text, included by system.j2
    estimation/<version>/user.j2      the block that wraps the description

v1 is the pre-session-4 prompt (no parameters); v2, the default, follows the request's prompt
parameters (project type, detail level, output format) and wraps the description in
<project_description>.

This module is the only code that reads them. A version is never edited to change behaviour: a
new behaviour, including other examples, goes into a new folder (`v2/`), and the version name is
the only thing callers change. `v1` renders exactly the prompts the service built in Python
before the templates existed (checked against snapshots in `tests/fixtures/prompts/v1/`), so
the response cache keys and the providers' prompt caches did not change.
"""

import re
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.schemas.estimation import EstimationRequest
from app.schemas.parameters import DEFAULT_PROMPT_PARAMETERS, PromptParameters
from app.schemas.prompts import EstimationExample

PROMPTS_DIR = Path(__file__).resolve().parent
USE_CASE = "estimation"
# v2 (session 4) follows the prompt parameters; v1 is kept unchanged.
DEFAULT_PROMPT_VERSION = "v2"

_VERSION_RE = re.compile(r"v[1-9][0-9]*")
_EXAMPLE_OPEN_RE = re.compile(r"<example\b")
_EXAMPLE_RE = re.compile(
    r'<example index="(?P<index>\d+)">\n'
    r"<meeting_summary>\n(?P<summary>.*?)\n</meeting_summary>\n"
    r"<estimation>\n(?P<estimation>.*?)\n</estimation>\n"
    r"</example>",
    re.DOTALL,
)

# The output is a prompt, not HTML: no autoescaping, so Markdown, `<` and `&` stay as they are.
# StrictUndefined: a missing variable raises instead of rendering an empty string.
_env = Environment(
    loader=FileSystemLoader(PROMPTS_DIR),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
    autoescape=False,
    keep_trailing_newline=False,
)


class UnknownPromptVersionError(ValueError):
    """The prompt version is not a `v<number>` name or has no folder."""


class MalformedExamplesError(ValueError):
    """A version's `examples.j2` does not follow the expected structure."""


def _template(version: str, name: str):
    """Load `<use_case>/<version>/<name>`, validating the version before any file is read."""
    if not isinstance(version, str) or not _VERSION_RE.fullmatch(version):
        raise UnknownPromptVersionError(f"Invalid prompt version {version!r}: expected v1, v2, ...")
    if not (PROMPTS_DIR / USE_CASE / version).is_dir():
        raise UnknownPromptVersionError(f"Unknown prompt version {version!r}.")
    return _env.get_template(f"{USE_CASE}/{version}/{name}")


def _parameter_values(parameters: PromptParameters) -> dict[str, str]:
    return {
        "project_type": parameters.project_type.value,
        "detail_level": parameters.detail_level.value,
        "output_format": parameters.output_format.value,
    }


def render_system_prompt(
    use_examples: bool = True,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    version: str = DEFAULT_PROMPT_VERSION,
) -> str:
    """The system prompt of a version for some prompt parameters, with or without its examples.

    Versions that do not use the parameters (v1) ignore them.
    """
    template = _template(version, "system.j2")
    return template.render(use_examples=use_examples, **_parameter_values(parameters))


def render_user_message(
    description: str,
    version: str = DEFAULT_PROMPT_VERSION,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
) -> str:
    """The user message wrapping the description. Rejects empty input before rendering.

    The text is also passed as `transcription`, the name v1's template uses.
    """
    if not description or not description.strip():
        raise ValueError("The description is empty.")
    text = description.strip()
    return _template(version, "user.j2").render(
        description=text, transcription=text, **_parameter_values(parameters)
    )


def render_estimation_prompt(
    request: EstimationRequest, version: str = DEFAULT_PROMPT_VERSION
) -> tuple[str, str]:
    """`(system, user)` for a request, to send as separate system and user messages."""
    return (
        render_system_prompt(request.use_examples, request.parameters, version),
        render_user_message(request.description, version, request.parameters),
    )


@lru_cache
def load_examples(version: str = DEFAULT_PROMPT_VERSION) -> list[EstimationExample]:
    """A version's examples, read back from its `examples.j2`, in order.

    Raises MalformedExamplesError when a block cannot be read or the indexes are not 1, 2, 3...
    Callers must not mutate the returned list (it is cached per version).
    """
    text = _template(version, "examples.j2").render()
    matches = list(_EXAMPLE_RE.finditer(text))
    if len(matches) != len(_EXAMPLE_OPEN_RE.findall(text)):
        raise MalformedExamplesError(f"Prompt version {version!r}: unreadable <example> block.")
    examples = []
    for position, match in enumerate(matches, start=1):
        if int(match["index"]) != position:
            raise MalformedExamplesError(
                f"Prompt version {version!r}: example index {match['index']}, expected {position}."
            )
        if not match["summary"].strip() or not match["estimation"].strip():
            raise MalformedExamplesError(
                f"Prompt version {version!r}: example {position} is empty."
            )
        examples.append(EstimationExample(match["summary"], match["estimation"]))
    return examples

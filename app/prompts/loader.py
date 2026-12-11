"""Jinja2 loader for the versioned prompt templates (session 4).

The prompts are software artifacts kept apart from the code: `app/prompts/<use_case>/<version>/`
holds one template per message (`examples.j2` is plain text data, read back with
`load_examples()`). For the estimation use case:

    estimation/<version>/system.j2    role, rules, output format, handling of the user text
    estimation/<version>/examples.j2  the CAG examples, plain text, included by system.j2
    estimation/<version>/user.j2      the block that wraps the description

v1 is the pre-session-4 prompt (no parameters); v2 follows the request's prompt parameters
(project type, detail level, output format) and wraps the description in <project_description>;
v3, the default, keeps v2's instructions but includes only the examples of the request's project
type (`select_examples()`), rendered by its system template with a for loop.

This module is the only code that reads them. A version is never edited to change behaviour: a
new behaviour, including other examples, goes into a new folder (`v2/`), and the version name is
the only thing callers change. `v1` renders exactly the prompts the service built in Python
before the templates existed (checked against snapshots in `tests/fixtures/prompts/v1/`), so
the response cache keys and the providers' prompt caches did not change.
"""

import hashlib
import re
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.logging_config import get_logger
from app.schemas.estimation import EstimationRequest
from app.schemas.parameters import DEFAULT_PROMPT_PARAMETERS, ProjectType, PromptParameters
from app.schemas.prompts import EstimationExample

log = get_logger(__name__)

PROMPTS_DIR = Path(__file__).resolve().parent
USE_CASE = "estimation"
# v3 (session 4 bonus) selects the examples by project type; v1 and v2 stay unchanged.
DEFAULT_PROMPT_VERSION = "v3"
# Versions that predate the prompt parameters and ignore them.
VERSIONS_WITHOUT_PARAMETERS = frozenset({"v1"})

_VERSION_RE = re.compile(r"v[1-9][0-9]*")
_EXAMPLE_OPEN_RE = re.compile(r"<example\b")
_EXAMPLE_RE = re.compile(
    r'<example index="(?P<index>\d+)"(?: project_type="(?P<project_type>[a-z_]+)")?>\n'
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


def check_version(version: str) -> str:
    """The version itself when it is a `v<number>` name with a folder; raises otherwise, before
    any file is read."""
    if not isinstance(version, str) or not _VERSION_RE.fullmatch(version):
        raise UnknownPromptVersionError(f"Invalid prompt version {version!r}: expected v1, v2, ...")
    if not (PROMPTS_DIR / USE_CASE / version).is_dir():
        raise UnknownPromptVersionError(f"Unknown prompt version {version!r}.")
    return version


def _template(version: str, name: str):
    """Load `<use_case>/<version>/<name>`, validating the version before any file is read."""
    return _env.get_template(f"{USE_CASE}/{check_version(version)}/{name}")


def available_versions() -> list[str]:
    """The existing prompt versions of the use case, in numeric order (v1, v2, ..., v10)."""
    folders = [
        p.name
        for p in (PROMPTS_DIR / USE_CASE).iterdir()
        if p.is_dir() and _VERSION_RE.fullmatch(p.name) and (p / "system.j2").is_file()
    ]
    return sorted(folders, key=lambda name: int(name[1:]))


def uses_parameters(version: str) -> bool:
    """Whether a version's prompt follows the prompt parameters (v1 predates them)."""
    return check_version(version) not in VERSIONS_WITHOUT_PARAMETERS


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _log_render(version: str, template: str, text: str, **fields: object) -> None:
    """`prompt_rendered` at DEBUG: version, template, hash prefix and length, never the text."""
    log.debug(
        "prompt_rendered",
        version=version,
        template=template,
        sha256=_sha256(text),
        chars=len(text),
        **fields,
    )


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

    Versions that do not use the parameters (v1) ignore them. The selected examples are passed
    as `examples` (v1 and v2 include their whole examples file instead; v3 renders the list).
    """
    template = _template(version, "system.j2")
    examples = select_examples(version, parameters.project_type) if use_examples else []
    text = template.render(
        use_examples=use_examples,
        examples=[
            {"meeting_summary": e.meeting_summary, "estimation": e.estimation} for e in examples
        ],
        **_parameter_values(parameters),
    )
    _log_render(version, "system.j2", text, example_count=len(examples))
    return text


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
    message = _template(version, "user.j2").render(
        description=text, transcription=text, **_parameter_values(parameters)
    )
    _log_render(version, "user.j2", message)
    return message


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
        project_type = match["project_type"]
        if project_type is not None and project_type not in {t.value for t in ProjectType}:
            raise MalformedExamplesError(
                f"Prompt version {version!r}: example {position} has an unknown project_type "
                f"{project_type!r}."
            )
        examples.append(
            EstimationExample(
                match["summary"],
                match["estimation"],
                ProjectType(project_type) if project_type is not None else None,
            )
        )
    return examples


def select_examples(version: str, project_type: ProjectType) -> list[EstimationExample]:
    """The examples a version's system prompt includes for a project type: those of the type
    when the version labels its examples with one (v3, a metadata filter: the seam a semantic
    retrieval will replace), all of them otherwise (v1, v2)."""
    examples = load_examples(version)
    if examples and all(e.project_type is not None for e in examples):
        return [e for e in examples if e.project_type is ProjectType(project_type)]
    return list(examples)

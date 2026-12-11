"""Data read from the prompt templates.

`EstimationExample` is one CAG example of a prompt version, as `app.prompts.loader.load_examples()`
reads it back from that version's `examples.j2` (used by `GET /api/v1/context` and the dataset
tests). The examples themselves live only in the templates.
"""

from dataclasses import dataclass

from app.schemas.parameters import ProjectType


@dataclass(frozen=True)
class EstimationExample:
    """A past estimation: what the client asked for, and the estimation produced (Markdown).
    `project_type` labels it in versions that select examples by type (v3); None otherwise."""

    meeting_summary: str
    estimation: str
    project_type: ProjectType | None = None

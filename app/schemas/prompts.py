"""Data read from the prompt templates.

`EstimationExample` is one CAG example of a prompt version, as `app.prompts.loader.load_examples()`
reads it back from that version's `examples.j2` (used by `GET /api/v1/context` and the dataset
tests). The examples themselves live only in the templates.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EstimationExample:
    """A past estimation: what the client asked for, and the estimation produced (Markdown)."""

    meeting_summary: str
    estimation: str

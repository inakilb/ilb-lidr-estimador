"""Prompt parameters of an estimation request (session 4): what the user chooses instead of
writing the prompt.

`ProjectType`, `DetailLevel` and `OutputFormat` are the session 4 brief's enums; `ProjectType`
adds `website` and `ecommerce`, the kinds of project of this project's examples. The service
passes them to the prompt templates as `PromptParameters`.

Standard library only: `app.schemas.estimation` (the HTTP contract) and `app.schemas.results`
(the service result) both import it, and it must not create a cycle between them.
"""

from dataclasses import dataclass
from enum import Enum


class ProjectType(str, Enum):
    MOBILE_APP = "mobile_app"
    WEB_SAAS = "web_saas"
    INTERNAL_TOOL = "internal_tool"
    DATA_PIPELINE = "data_pipeline"
    WEBSITE = "website"
    ECOMMERCE = "ecommerce"


class DetailLevel(str, Enum):
    SUMMARY = "summary"
    MEDIUM = "medium"
    DETAILED = "detailed"


class OutputFormat(str, Enum):
    PHASES_TABLE = "phases_table"
    LINE_ITEMS = "line_items"
    NARRATIVE = "narrative"


@dataclass(frozen=True)
class PromptParameters:
    """The three choices that shape the prompt."""

    project_type: ProjectType
    detail_level: DetailLevel
    output_format: OutputFormat


# Not an API default: the API requires the three fields. Used only where no request exists:
# GET /api/v1/context without query parameters, the defaults GET /api/v1/config suggests, and
# the LLM service's keyword default for internal callers. phases_table + detailed is the format
# closest to the pre-session-4 output; web_saas is the brief's generic web type.
DEFAULT_PROMPT_PARAMETERS = PromptParameters(
    project_type=ProjectType.WEB_SAAS,
    detail_level=DetailLevel.DETAILED,
    output_format=OutputFormat.PHASES_TABLE,
)

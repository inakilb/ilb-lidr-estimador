"""Versioned prompt templates and their loader (spec: prompt-templates)."""

import hashlib
import re

import pytest
from jinja2 import FileSystemLoader, UndefinedError

from app.prompts import loader
from app.prompts.loader import (
    DEFAULT_PROMPT_VERSION,
    MalformedExamplesError,
    UnknownPromptVersionError,
    available_versions,
    load_examples,
    render_estimation_prompt,
    render_system_prompt,
    render_user_message,
    select_examples,
    uses_parameters,
)
from app.schemas.estimation import EstimationRequest
from app.schemas.parameters import (
    DEFAULT_PROMPT_PARAMETERS,
    DetailLevel,
    OutputFormat,
    ProjectType,
    PromptParameters,
)
from app.schemas.prompts import EstimationExample
from helpers import REPO_ROOT, events

SNAPSHOTS = REPO_ROOT / "tests" / "fixtures" / "prompts" / "v1"
V1 = REPO_ROOT / "app" / "prompts" / "estimation" / "v1"
V2 = REPO_ROOT / "app" / "prompts" / "estimation" / "v2"
NARRATIVE = PromptParameters(ProjectType.ECOMMERCE, DetailLevel.SUMMARY, OutputFormat.NARRATIVE)
NARRATIVE_BODY = {
    "project_type": "ecommerce",
    "detail_level": "summary",
    "output_format": "narrative",
}


def params(output_format="phases_table", detail_level="detailed", project_type="web_saas"):
    return PromptParameters(
        ProjectType(project_type), DetailLevel(detail_level), OutputFormat(output_format)
    )


SAMPLE = (SNAPSHOTS / "sample_transcription.txt").read_text()


def snapshot(name: str) -> str:
    return (SNAPSHOTS / f"{name}.txt").read_text()


@pytest.fixture
def prompts_dir(tmp_path, monkeypatch):
    """A temporary prompts folder for the loader, with v1 copied, so tests can add versions."""
    (tmp_path / "estimation").mkdir()
    for name in ("system.j2", "user.j2", "examples.j2"):
        target = tmp_path / "estimation" / "v1" / name
        target.parent.mkdir(exist_ok=True)
        target.write_text((V1 / name).read_text())
    monkeypatch.setattr(loader, "PROMPTS_DIR", tmp_path)
    monkeypatch.setattr(loader._env, "loader", FileSystemLoader(tmp_path))
    loader._env.cache.clear()
    load_examples.cache_clear()
    yield tmp_path
    loader._env.cache.clear()
    load_examples.cache_clear()


def add_version(prompts_dir, version: str, examples: str):
    folder = prompts_dir / "estimation" / version
    folder.mkdir()
    for name in ("system.j2", "user.j2"):
        text = (V1 / name).read_text().replace("estimation/v1/", f"estimation/{version}/")
        (folder / name).write_text(text)
    (folder / "examples.j2").write_text(examples)


# --------------------------------------------------------------------------- layout


def test_v1_templates_exist():
    assert {p.name for p in V1.iterdir()} >= {"system.j2", "user.j2", "examples.j2"}


def test_system_template_includes_the_examples_and_holds_none():
    system = (V1 / "system.j2").read_text()
    assert '{% include "estimation/v1/examples.j2" %}' in system
    assert all(e.meeting_summary not in system for e in load_examples())


def test_examples_template_is_plain_text():
    text = (V1 / "examples.j2").read_text()
    assert not any(marker in text for marker in ("{{", "{%", "{#"))


# --------------------------------------------------------------------------- v1 snapshots


def test_system_prompt_with_examples_matches_snapshot():
    assert render_system_prompt(True, version="v1") == snapshot("system_with_examples")


def test_system_prompt_without_examples_matches_snapshot():
    prompt = render_system_prompt(False, version="v1")
    assert prompt == snapshot("system_without_examples")
    assert "example" not in prompt.lower()


def test_user_message_matches_snapshot():
    assert render_user_message(SAMPLE, "v1") == snapshot("user_message")


def test_rendering_is_deterministic():
    assert render_system_prompt(True) == render_system_prompt(True)
    assert render_user_message(SAMPLE) == render_user_message(SAMPLE)


# --------------------------------------------------------------------------- loader


def test_estimation_prompt_pair_for_a_request():
    request = EstimationRequest(description=SAMPLE, **NARRATIVE_BODY)
    assert render_estimation_prompt(request) == (
        render_system_prompt(True, NARRATIVE),
        render_user_message(request.description, parameters=NARRATIVE),
    )
    no_examples = EstimationRequest(description=SAMPLE, use_examples=False, **NARRATIVE_BODY)
    assert render_estimation_prompt(no_examples)[0] == render_system_prompt(False, NARRATIVE)


def test_transcription_markup_is_not_escaped():
    message = render_user_message('Presupuesto < 15.000 EUR & "urgente" <b>ya</b>')
    assert 'Presupuesto < 15.000 EUR & "urgente" <b>ya</b>' in message
    assert "&lt;" not in message and "&amp;" not in message


@pytest.mark.parametrize("transcription", ["", "   \n\t "])
def test_empty_transcription_rejected_before_rendering(transcription, monkeypatch):
    def no_render(*args, **kwargs):
        raise AssertionError("a template was loaded")

    monkeypatch.setattr(loader, "_template", no_render)
    with pytest.raises(ValueError, match="empty"):
        render_user_message(transcription)


def test_missing_variable_fails_loudly():
    with pytest.raises(UndefinedError):
        loader._template(DEFAULT_PROMPT_VERSION, "user.j2").render()


# --------------------------------------------------------------------------- versions


def test_default_version_is_v3():
    assert DEFAULT_PROMPT_VERSION == "v3"


def test_unknown_version_rejected():
    with pytest.raises(UnknownPromptVersionError, match="v9"):
        render_system_prompt(True, version="v9")
    with pytest.raises(UnknownPromptVersionError, match="v9"):
        load_examples("v9")


@pytest.mark.parametrize("version", ["../config", "v1/../v1", "V1", "latest", "v0", "", "v1 "])
def test_invalid_version_rejected_before_reading(version, monkeypatch):
    def no_read(*args, **kwargs):
        raise AssertionError("a file was read")

    monkeypatch.setattr(loader._env, "get_template", no_read)
    with pytest.raises(UnknownPromptVersionError):
        render_system_prompt(True, version=version)


def test_new_version_is_just_a_folder(prompts_dir):
    examples = (V1 / "examples.j2").read_text()
    add_version(prompts_dir, "v3", examples)
    assert render_system_prompt(True, version="v3") == render_system_prompt(True, version="v1")


# --------------------------------------------------------------------------- examples


def test_examples_read_back_in_prompt_order():
    examples = load_examples("v1")
    assert len(examples) == 7
    assert all(isinstance(e, EstimationExample) for e in examples)
    prompt = render_system_prompt(True, version="v1")
    positions = [prompt.index(e.estimation) for e in examples]
    assert positions == sorted(positions)
    assert all(e.meeting_summary in prompt for e in examples)


def test_example_count_matches_the_blocks():
    text = (V1 / "examples.j2").read_text()
    assert text.count('<example index="') == len(load_examples("v1"))


def test_new_example_needs_no_template_change(prompts_dir):
    examples = (
        (V1 / "examples.j2")
        .read_text()
        .replace(
            "</examples>",
            '\n<example index="8">\n<meeting_summary>\nA tiny new project.\n</meeting_summary>\n'
            "<estimation>\n## Estimate: tiny\n</estimation>\n</example>\n</examples>",
        )
    )
    add_version(prompts_dir, "v3", examples)
    loaded = load_examples("v3")
    assert len(loaded) == 8 and loaded[-1].meeting_summary == "A tiny new project."
    assert "A tiny new project." in render_system_prompt(True, version="v3")


def example_block(index: int, *, with_estimation: bool = True) -> str:
    estimation = "<estimation>\nY\n</estimation>\n" if with_estimation else ""
    return (
        f'<example index="{index}">\n<meeting_summary>\nX\n</meeting_summary>\n'
        f"{estimation}</example>"
    )


MISSING_ESTIMATION = f"<examples>\n{example_block(1, with_estimation=False)}\n</examples>"
SKIPPED_INDEX = f"<examples>\n{example_block(1)}\n\n{example_block(3)}\n</examples>"


@pytest.mark.parametrize(
    "examples", [MISSING_ESTIMATION, SKIPPED_INDEX], ids=["missing-estimation", "skipped-index"]
)
def test_malformed_examples_rejected(prompts_dir, examples):
    add_version(prompts_dir, "v3", examples)
    with pytest.raises(MalformedExamplesError, match="v3"):
        load_examples("v3")


# --------------------------------------------------------------------------- version v2


def test_v2_templates_exist_and_include_their_examples():
    assert {p.name for p in V2.iterdir()} >= {"system.j2", "user.j2", "examples.j2"}
    assert '{% include "estimation/v2/examples.j2" %}' in (V2 / "system.j2").read_text()
    assert load_examples("v2") == load_examples("v1")


def test_v2_description_inside_its_block():
    message = render_user_message(SAMPLE)
    assert message.startswith(f"<project_description>\n{SAMPLE}\n</project_description>")


def test_v2_format_keyword_only_when_requested():
    table = render_system_prompt(True, params("phases_table"))
    narrative = render_system_prompt(True, params("narrative"))
    assert "phases_table" in table and "Tarea | Horas | Coste (EUR)" in table
    assert "phases_table" not in narrative and "Tarea | Horas | Coste (EUR)" not in narrative
    assert "Task breakdown format: narrative" in narrative
    assert "Task breakdown format: line_items" in render_system_prompt(True, params("line_items"))


def test_v2_assumptions_per_phase_only_when_detailed():
    detailed = render_system_prompt(False, params(detail_level="detailed"))
    summary = render_system_prompt(False, params(detail_level="summary"))
    assert "assumptions per phase" in detailed
    assert "assumptions per phase" not in summary
    assert "`### Supuestos`" in detailed and "`### Supuestos`" not in summary
    assert "`### Equipo recomendado`, `### Duración estimada`" in summary


def test_v2_project_type_in_the_role():
    prompt = render_system_prompt(True, params(project_type="data_pipeline"))
    assert "experience in data pipeline projects" in prompt


def test_v2_every_combination_renders_deterministically():
    for project_type in ProjectType:
        for detail_level in DetailLevel:
            for output_format in OutputFormat:
                for use_examples in (True, False):
                    p = PromptParameters(project_type, detail_level, output_format)
                    prompt = render_system_prompt(use_examples, p)
                    assert prompt == render_system_prompt(use_examples, p)
                    assert ("<examples>" in prompt) is use_examples


def test_v2_without_examples_has_no_reference_to_them():
    prompt = render_system_prompt(False, DEFAULT_PROMPT_PARAMETERS)
    assert "example" not in prompt.lower()


@pytest.mark.parametrize("parameters", [DEFAULT_PROMPT_PARAMETERS, NARRATIVE])
def test_v1_unchanged_whatever_the_parameters(parameters):
    assert render_system_prompt(True, parameters, "v1") == snapshot("system_with_examples")
    assert render_system_prompt(False, parameters, "v1") == snapshot("system_without_examples")
    assert render_user_message(SAMPLE, "v1", parameters) == snapshot("user_message")


# --------------------------------------------------------------------------- version v3

V3 = REPO_ROOT / "app" / "prompts" / "estimation" / "v3"


def test_versions_and_their_parameters():
    assert available_versions() == ["v1", "v2", "v3"]
    assert (uses_parameters("v1"), uses_parameters("v2"), uses_parameters("v3")) == (
        False,
        True,
        True,
    )
    with pytest.raises(UnknownPromptVersionError):
        uses_parameters("../v1")


def test_v3_templates_render_the_selected_examples():
    system = (V3 / "system.j2").read_text()
    assert "{% for example in examples %}" in system and "{% include" not in system
    assert {p.name for p in V3.iterdir()} >= {"system.j2", "user.j2", "examples.j2"}
    assert render_user_message(SAMPLE, "v3").startswith("<project_description>")


@pytest.mark.parametrize("project_type", list(ProjectType), ids=lambda t: t.value)
def test_v3_includes_only_the_examples_of_the_type(project_type):
    selected = select_examples("v3", project_type)
    assert len(selected) >= 3 and {e.project_type for e in selected} == {project_type}
    prompt = render_system_prompt(True, params(project_type=project_type.value), "v3")
    for example in load_examples("v3"):
        assert (example.meeting_summary in prompt) is (example.project_type is project_type)
    numbers = [int(n) for n in re.findall(r'<example index="(\d+)">', prompt)]
    assert numbers == list(range(1, len(selected) + 1))


def test_v3_without_examples_has_no_reference_to_them():
    prompt = render_system_prompt(False, params(project_type="mobile_app"), "v3")
    assert "example" not in prompt.lower()


def test_v1_and_v2_select_every_example():
    assert select_examples("v2", ProjectType.MOBILE_APP) == load_examples("v2")
    assert select_examples("v1", ProjectType.DATA_PIPELINE) == load_examples("v1")


def test_unknown_project_type_in_examples_rejected(prompts_dir):
    examples = (
        '<examples>\n<example index="1" project_type="spaceship">\n<meeting_summary>\nX\n'
        "</meeting_summary>\n<estimation>\nY\n</estimation>\n</example>\n</examples>"
    )
    add_version(prompts_dir, "v3", examples)
    with pytest.raises(MalformedExamplesError, match="spaceship"):
        load_examples("v3")


# --------------------------------------------------------------------------- render log


def test_render_is_logged_with_a_hash_and_never_the_text(caplog):
    with caplog.at_level("DEBUG", logger="app.prompts.loader"):
        system = render_system_prompt(True, params(project_type="ecommerce"), "v3")
        message = render_user_message(SAMPLE, "v3")
    rendered = events(caplog, "prompt_rendered")
    assert [(e["version"], e["template"]) for e in rendered] == [
        ("v3", "system.j2"),
        ("v3", "user.j2"),
    ]
    assert rendered[0]["sha256"] == hashlib.sha256(system.encode()).hexdigest()[:16]
    assert rendered[0]["chars"] == len(system) and rendered[0]["example_count"] == 3
    assert rendered[1]["sha256"] == hashlib.sha256(message.encode()).hexdigest()[:16]
    assert "example_count" not in rendered[1]
    assert SAMPLE not in caplog.text and "Bodegas" not in caplog.text

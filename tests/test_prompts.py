"""Versioned prompt templates and their loader (spec: prompt-templates)."""

import pytest
from jinja2 import FileSystemLoader, UndefinedError

from app.prompts import loader
from app.prompts.loader import (
    DEFAULT_PROMPT_VERSION,
    MalformedExamplesError,
    UnknownPromptVersionError,
    load_examples,
    render_estimation_prompt,
    render_system_prompt,
    render_user_message,
)
from app.schemas.estimation import EstimationRequest
from app.schemas.prompts import EstimationExample
from helpers import REPO_ROOT

SNAPSHOTS = REPO_ROOT / "tests" / "fixtures" / "prompts" / "v1"
V1 = REPO_ROOT / "app" / "prompts" / "estimation" / "v1"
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
    assert render_system_prompt(True) == snapshot("system_with_examples")


def test_system_prompt_without_examples_matches_snapshot():
    prompt = render_system_prompt(False)
    assert prompt == snapshot("system_without_examples")
    assert "example" not in prompt.lower()


def test_user_message_matches_snapshot():
    assert render_user_message(SAMPLE) == snapshot("user_message")


def test_rendering_is_deterministic():
    assert render_system_prompt(True) == render_system_prompt(True)
    assert render_user_message(SAMPLE) == render_user_message(SAMPLE)


# --------------------------------------------------------------------------- loader


def test_estimation_prompt_pair_for_a_request():
    request = EstimationRequest(transcription=SAMPLE)
    assert render_estimation_prompt(request) == (
        render_system_prompt(True),
        render_user_message(request.transcription),
    )
    no_examples = EstimationRequest(transcription=SAMPLE, use_examples=False)
    assert render_estimation_prompt(no_examples)[0] == render_system_prompt(False)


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


def test_default_version_is_v1():
    assert DEFAULT_PROMPT_VERSION == "v1"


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
    add_version(prompts_dir, "v2", examples)
    assert render_system_prompt(True, version="v2") == render_system_prompt(True)


# --------------------------------------------------------------------------- examples


def test_examples_read_back_in_prompt_order():
    examples = load_examples("v1")
    assert len(examples) == 7
    assert all(isinstance(e, EstimationExample) for e in examples)
    prompt = render_system_prompt(True)
    positions = [prompt.index(e.estimation) for e in examples]
    assert positions == sorted(positions)
    assert all(e.meeting_summary in prompt for e in examples)


def test_example_count_matches_the_blocks():
    text = (V1 / "examples.j2").read_text()
    assert text.count('<example index="') == len(load_examples())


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
    add_version(prompts_dir, "v2", examples)
    loaded = load_examples("v2")
    assert len(loaded) == 8 and loaded[-1].meeting_summary == "A tiny new project."
    assert "A tiny new project." in render_system_prompt(True, version="v2")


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
    add_version(prompts_dir, "v2", examples)
    with pytest.raises(MalformedExamplesError, match="v2"):
        load_examples("v2")

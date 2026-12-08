# Spec

## MODIFIED Requirements

### Requirement: Folder structure validated

The test suite SHALL fail when any path of the course layout is missing:

- `app/__init__.py`, `app/main.py`, `app/config.py`;
- `app/routers/__init__.py`, `app/routers/estimations.py`;
- `app/services/__init__.py`, `app/services/llm_service.py`;
- `app/prompts/__init__.py`, `app/prompts/loader.py`, `app/prompts/estimation/v1/system.j2`, `app/prompts/estimation/v1/user.j2`, `app/prompts/estimation/v1/examples.j2`;
- `.env.example`, `.gitignore`, `pyproject.toml`, `README.md`.

It SHALL also fail when `.env` is not ignored by git, or when `.env.example` contains a non-empty value. Additional files and folders SHALL NOT make it fail.

#### Scenario: Missing required file

- **WHEN** a required path such as `app/services/llm_service.py` does not exist
- **THEN** the structure test fails and names the missing path

#### Scenario: Extra folders allowed

- **WHEN** the repository contains extra folders such as `transcripciones/` or `openspec/`
- **THEN** the structure test passes

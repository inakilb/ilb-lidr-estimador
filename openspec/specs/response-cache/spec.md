# Spec

## Purpose

Defines the optional exact-match response cache (`app/services/cache.py`, Redis), shared by the API and the chat because it sits in the LLM service: the key (a SHA-256 of everything sent to the LLM, never `evaluate`), the stored entry (estimation, usage, cost, timing, never the transcription), zero-cost hits that report the saved call, the `use_cache` bypass that overwrites, the five statuses, fail-open behaviour on any Redis error, streaming hits, and the cache module behind a small interface. The cache is off unless `REDIS_URL` is set.

## Requirements

### Requirement: Exact-match cache key

The cache key SHALL be `estimation:v1:` followed by the SHA-256 hex digest of a canonical JSON object (sorted keys) holding everything that changes the request sent to the LLM:

- the system prompt text (so the prompt version, the prompt parameters and the `use_examples` variant);
- the user message (the delimited description);
- the provider;
- the model;
- the model's request options from the catalog;
- `max_tokens`.

The key SHALL NOT depend on `evaluate` or `use_cache`. The `v1` prefix SHALL change when the stored format changes.

#### Scenario: Same request, same key

- **WHEN** two requests have the same description, prompt parameters, provider, model and `use_examples`
- **THEN** they have the same key, whatever their `evaluate` value

#### Scenario: Anything sent to the LLM changes the key

- **WHEN** two requests differ in the description, a prompt parameter, the provider, the model or `use_examples`
- **THEN** their keys differ

#### Scenario: Prompt edits invalidate

- **WHEN** the system prompt text changes (for example, an example estimation is edited)
- **THEN** requests made after the change get keys different from those made before it

#### Scenario: New prompt version invalidates

- **WHEN** a request is made after the default prompt version changed from `v1` to `v2`
- **THEN** its key differs from the key of the same request made with `v1`, so entries stored with `v1` are never served

### Requirement: Stored entry

On a successful estimation (miss or bypass), the service SHALL store under the key, with the configured TTL, a JSON object with:

- the estimation text;
- `provider`, `model` and `use_examples`;
- the four token counts;
- `estimated_cost_usd`, `llm_duration_ms` and `first_token_ms`;
- `cached_at`, the UTC time it was stored.

The entry SHALL NOT contain the transcription, the evaluation or any key. The service SHALL NOT store anything for:

- an `IncompleteEstimationError`;
- a provider failure;
- a stream closed before it ended.

A refusal (an answer that is not an estimation) SHALL be stored like any other answer.

#### Scenario: Entry after a call

- **WHEN** a miss ends with an estimation
- **THEN** the cache holds an entry with the estimation, the real usage, cost and timing and `cached_at`, without the transcription, expiring after the TTL

#### Scenario: Nothing stored for a cancelled stream

- **WHEN** a stream is closed before its last event
- **THEN** no entry is stored

#### Scenario: Nothing stored for an incomplete answer

- **WHEN** the call ends in `IncompleteEstimationError`
- **THEN** no entry is stored

### Requirement: Cache hit

When `use_cache` is true and the key has an entry, the service SHALL NOT call the LLM. It SHALL return a result built from the entry:

- the stored estimation, provider, model and `use_examples`;
- all four token counts 0, `estimated_cost_usd` 0 and `llm_duration_ms` `None`;
- cache status `hit`;
- a saved-call record with the stored usage, cost, `llm_duration_ms`, `first_token_ms` and `cached_at`.

When the request asks for the evaluation, the service SHALL evaluate the stored text again; otherwise the evaluation SHALL be `None`.

#### Scenario: Hit costs nothing

- **WHEN** the same request is made twice and the cache is available
- **THEN** the second one makes no LLM call, has status `hit`, usage 0 and cost 0, and its saved record holds the first call's usage and cost

#### Scenario: One entry for both evaluate values

- **WHEN** a request with `evaluate` true is followed by the same request with `evaluate` false
- **THEN** the second is a hit with the same estimation text and no evaluation

### Requirement: Bypass and overwrite

With `use_cache` false, the service SHALL call the LLM even when an entry exists, SHALL return status `bypass` with the real usage and cost, and SHALL store the fresh result under the key, replacing any previous entry.

#### Scenario: Bypass refreshes the entry

- **WHEN** a request is cached, the same request is sent with `use_cache` false, and then again with `use_cache` true
- **THEN** the second makes an LLM call (status `bypass`), and the third is a hit returning the second call's estimation

### Requirement: Cache statuses

Every result SHALL carry one cache status:

- `hit`: served from the cache;
- `miss`: no entry; the LLM was called and the result stored;
- `bypass`: `use_cache` false; the LLM was called and the result stored;
- `disabled`: no cache configured (`REDIS_URL` empty);
- `unavailable`: the cache could not be read or written; the LLM was called, and nothing could be stored.

#### Scenario: Disabled by default

- **WHEN** `REDIS_URL` is not set
- **THEN** every result has status `disabled`, the LLM is always called, and no Redis connection is attempted

### Requirement: Fail open

A cache error (connection refused, timeout, wrong credentials, a command the user is not allowed to run, any Redis error) SHALL NOT fail the estimation. The service SHALL log `cache_unavailable` with the error type, call the LLM and return status `unavailable`. Redis connections SHALL use short connect and read timeouts, so a down cache adds at most about one second per request.

#### Scenario: Redis down

- **WHEN** `REDIS_URL` points to a server that is not running
- **THEN** the estimation succeeds with status `unavailable`, and `cache_unavailable` is logged

#### Scenario: Wrong password

- **WHEN** the server refuses `REDIS_PASSWORD`
- **THEN** the estimation succeeds with status `unavailable`, `cache_unavailable` is logged with `error_type` `AuthenticationError`, and the password appears nowhere

### Requirement: Streaming hit

For `stream_estimation()`, a hit SHALL deliver the stored estimation as a single text delta, followed by the hit result. A miss or bypass SHALL stream as usual and store the entry only after the stream has ended normally.

#### Scenario: Hit as one delta

- **WHEN** a streamed request is a hit
- **THEN** the stream yields exactly one delta equal to the stored estimation, no LLM call is made, and the result has status `hit`

#### Scenario: Streamed miss stored at the end

- **WHEN** a streamed miss ends normally
- **THEN** the entry is stored with the real usage, cost and `first_token_ms`

### Requirement: Cache module

The cache SHALL live in `app/services/cache.py`, behind a small interface (look up an entry, store an entry, check availability), so another cache (for example a semantic one) can be added later without changing the service's callers. The Redis client SHALL be created lazily from the settings, once per process, with the URL and, separately, `REDIS_USERNAME` and `REDIS_PASSWORD`, and SHALL NOT be created when `REDIS_URL` is empty.

#### Scenario: No client without a URL

- **WHEN** the settings have no `REDIS_URL`
- **THEN** no Redis client is created

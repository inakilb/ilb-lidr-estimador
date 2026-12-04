# Spec

## ADDED Requirements

### Requirement: Response cache events

The service SHALL log the response cache with these events, each with `key_prefix` (the first 16 hex characters of the digest, never the full key or the transcription):

- `cache_hit` (INFO): `provider`, `model`, `cached_at`, `saved_cost_usd`, `streamed`;
- `cache_miss` (DEBUG);
- `cache_stored` (DEBUG): `ttl_seconds`, `bypass` (whether the entry replaced one through `use_cache` false);
- `cache_unavailable` (WARNING): `operation` (`get`, `set` or `ping`) and `error_type` (an authentication failure is `AuthenticationError`), never the URL, the user or the password.

`estimation_generated` SHALL gain `response_cache`, the result's cache status (`miss`, `bypass`, `disabled` or `unavailable`). A hit makes no provider call, so it logs `cache_hit` and no `estimation_generated`. Together with the existing token fields, this keeps a response cache hit, a prompt cache hit (`cache_read_input_tokens` > 0) and a full-price call distinguishable in the logs.

#### Scenario: Hit logged

- **WHEN** a request is served from the cache
- **THEN** `cache_hit` is logged with the provider, model and saved cost, and no `estimation_generated` is logged

#### Scenario: Miss logged with its status

- **WHEN** a request misses and the LLM is called
- **THEN** `estimation_generated` has `response_cache` `miss` and `cache_stored` follows

#### Scenario: Nothing secret

- **WHEN** any cache event is logged
- **THEN** it contains neither the transcription, nor the full key, nor `REDIS_URL`, `REDIS_USERNAME` or `REDIS_PASSWORD`

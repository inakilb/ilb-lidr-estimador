# Spec

## ADDED Requirements

### Requirement: Cache settings

The settings SHALL include:

- `REDIS_URL`: the Redis connection URL for the response cache (`redis://` or `rediss://`), with host, port and optionally the database number. Empty or unset means the cache is off (the default).
- `REDIS_USERNAME`: the Redis ACL user. Optional; empty means Redis's `default` user.
- `REDIS_PASSWORD`: the Redis password. Optional; empty means no authentication. A secret.
- `CACHE_TTL_SECONDS`: the lifetime of a cached entry, a positive integer, default `86400` (24 hours).

`REDIS_URL` SHALL NOT carry credentials: a URL with a user or password part SHALL be a configuration error whose message points to `REDIS_USERNAME` and `REDIS_PASSWORD`, without echoing the URL. `REDIS_USERNAME` without `REDIS_PASSWORD` SHALL be a configuration error. Other invalid values (another URL scheme, a TTL that is not a positive integer) SHALL be configuration errors reported by field name without the value.

`REDIS_PASSWORD` SHALL NOT appear in logs, error messages, `/health` or the page. The connection details (`REDIS_URL`, `REDIS_USERNAME`) SHALL NOT be logged either. `.env.example` SHALL list the four variables with empty values and a comment.

#### Scenario: Cache off by default

- **WHEN** `REDIS_URL` is unset or empty
- **THEN** the settings load with the cache off and `CACHE_TTL_SECONDS` 86400

#### Scenario: Credentials in their own variables

- **WHEN** `REDIS_URL=redis://localhost:6379`, `REDIS_USERNAME=estimador` and `REDIS_PASSWORD` are set
- **THEN** the settings load, and the cache client authenticates as `estimador` with that password

#### Scenario: Credentials inside the URL

- **WHEN** `REDIS_URL=redis://estimador:secret@localhost:6379`
- **THEN** loading the settings fails with an error naming `redis_url` and pointing to `REDIS_USERNAME` and `REDIS_PASSWORD`, and the error does not contain `secret`

#### Scenario: User without a password

- **WHEN** `REDIS_USERNAME` is set and `REDIS_PASSWORD` is empty
- **THEN** loading the settings fails with an error naming `redis_password`

#### Scenario: Invalid URL

- **WHEN** `REDIS_URL=http://localhost:6379`
- **THEN** loading the settings fails with an error naming `redis_url`, without the value

#### Scenario: Invalid TTL

- **WHEN** `CACHE_TTL_SECONDS=0`
- **THEN** loading the settings fails with an error naming `cache_ttl_seconds`

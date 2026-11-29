# Spec

## MODIFIED Requirements

### Requirement: Logging from configuration

At startup the application SHALL configure structured logging (see `structured-logging`): JSON when `APP_ENV` is `production` and console output otherwise, with the `app` loggers at `LOG_LEVEL`. It SHALL add the request ID middleware to the application. If the configuration is invalid, the application SHALL still start, use INFO level with console output, and log the configuration problem as an `invalid_configuration` event.

#### Scenario: Configured level applied

- **WHEN** the application starts with `LOG_LEVEL=WARNING`
- **THEN** the `app` logger's effective level is WARNING

#### Scenario: Startup with invalid configuration

- **WHEN** the application starts and the configuration is invalid
- **THEN** startup succeeds, the `app` logger uses INFO level, and an `invalid_configuration` event naming the problem (without secret values) is logged

#### Scenario: Production renderer selected

- **WHEN** the application starts with `APP_ENV=production`
- **THEN** its log lines are JSON objects

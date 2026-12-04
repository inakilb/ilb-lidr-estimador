# Spec

## ADDED Requirements

### Requirement: Cache status in reports

The per-estimation report SHALL show the response cache status among the options, and, for a hit, the saved cost and the original date next to the metrics. The comparison's summary table SHALL have a "Caché" column with the status in Spanish (`acierto`, `fallo`, `forzada`, `desactivada` or `no disponible`), and its cost column SHALL show the cost of that request (0 for a hit). Entries stored before this change, which have no status, SHALL show "—".

#### Scenario: Hit in the comparison

- **WHEN** a session has the same transcription estimated twice, the second time from the cache
- **THEN** both rows are labelled `T1`, the "Caché" column shows `fallo` and `acierto`, and the second row's cost is 0

#### Scenario: Saved cost in the single report

- **WHEN** the report of a cached estimation is built
- **THEN** it shows the "desde caché" status, the saved cost and the original date

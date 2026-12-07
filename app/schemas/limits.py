"""Transcription length limits of the estimation request.

Kept apart from `app.schemas.estimation` (which imports the LLM service) and free of
dependencies, so the Streamlit chat can word its validation messages with the same numbers
without loading the service.
"""

# Same minimum as the course (session_2), counted after trimming surrounding whitespace.
MIN_TRANSCRIPTION_CHARS = 50
MAX_TRANSCRIPTION_CHARS = 50_000

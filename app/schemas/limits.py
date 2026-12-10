"""Length limits of the estimation request's `description`.

Free of dependencies, so the Streamlit chat can word its validation messages with the same
numbers without importing the API schemas. The session 4 brief allows 20 to 2,000 characters;
this project keeps 50 to 50,000, because meeting transcriptions (the usual description) reach
33,000 characters.
"""

# Same minimum as the course (session_2), counted after trimming surrounding whitespace.
MIN_DESCRIPTION_CHARS = 50
MAX_DESCRIPTION_CHARS = 50_000

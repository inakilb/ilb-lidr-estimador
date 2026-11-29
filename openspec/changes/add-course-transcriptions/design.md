# Design

## Context

`session_2_live` has `estimator/app/fixtures/long_transcription.txt` (311 lines, 5,474 words, 32,855 characters or 33,008 bytes, UTF-8, English) and `short_transcription.txt` (556 characters, English, hard-wrapped at about 80 columns).

The long one was read in full before adoption. It is a fictional discovery call ("Acme Foods": Marta, David, Pablo; agency: Lucia, Tom) with no real personal data.

The course uses them with `jq -Rs . < file` to build the JSON body. Our convention (step 7) is ready-to-send JSON bodies in `transcripciones/`, checked by `tests/test_transcripciones.py`. The main spec `service-verification` lists every sample file and its expected result. Request limits: 50 to 50,000 characters after trimming.

## Goals / Non-Goals

**Goals:**

- Bring in both fixtures in our format, with the text unchanged.
- Keep them sendable with the same one-line `curl -d @file` as the other samples.
- Record how the service handles a long, messy, contradictory meeting.

**Non-Goals:**

- Translating the fixtures to Spanish. English input is part of the test, and the answer must be in Spanish anyway.
- Preprocessing or two-phase extraction for long transcriptions (`session_2_live`'s `preprocessing` option). That is a candidate for the "optional parameter" improvement, not this one.
- Automated quality checks on the output: change 5 (evaluation).

## Decisions

- **JSON request bodies, not `.txt` copies.** The same format as the existing samples, so the README's loop and the tests treat all files alike. The original `.txt` stays available in the course branch, and the README names it.
- **File names describe content in Spanish**, like the others: `reunion-larga-restaurantes.json` and `reunion-corta-portal-saas.json`. They say both what the meeting is about and its length.
- **Text kept verbatim.**
  - The long fixture is wrapped with `json.dump(..., ensure_ascii=False, indent=2)`, so its line breaks (speaker turns, section markers) are preserved as `\n`. The model sees the same text as in the course.
  - The short fixture's hard line breaks are only wrapping. They are joined into spaces so the request reads as one paragraph, as it does in the course's rendered text. The words don't change.
  - Both are checked: the JSON's `transcription` equals the source text, normalized only in whitespace for the short one.
- **Expected results for the long meeting**, written so that one live run can judge them:
  - 200, in Spanish, with the seven sections;
  - covers **phase one** (reservation core, loyalty integration, BCN-Touch enrichment, Barcelona data migration, dashboards), with the later phases out of scope;
  - mentions the budget, either fitting it or flagging the gap.

  Exact hours aren't asserted. The run is recorded in the README as an observation, like the step 7 influence check.
- **Live checks: one call per file** with the default model (Haiku 4.5, through the running service).
  - **Cost:** the long one is about 8–9k transcription tokens plus the cached system prompt, about $0.02. The short one costs about $0.005.
  - The long output is read in full against the expectations above, and summarized in the README (key figures and how it handled the phases, the budget and the contradictions).

## Risks / Trade-offs

- [The long estimate may ignore the budget or include later phases] → That is the point of the test. Whatever happens is recorded honestly, and it is input for change 5 (evaluation) and the live session's prompt work.
- [English fixtures in a Spanish project] → Intentional, and stated in the README. They also exercise the "answer in Spanish" rule.
- [The 33 KB file makes diffs and the README loop output long] → The loop already prints only the first 300 characters of each response.

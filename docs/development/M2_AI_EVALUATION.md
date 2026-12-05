# M2 AI evaluation

M2 evaluates usable resume text against a versioned rubric for a specific job. It returns a Persian summary, a score explanation, criterion-level evidence, and missing criterion IDs for HR review.

## Implementation and decisions

- `jobinja/evaluation.py` validates the rubric and the provider response with Pydantic. It requires each criterion exactly once and checks that every evidence quote appears in the supplied text after whitespace normalization.
- Python calculates the score using full weight for supported criteria, half for partial support, and zero for explicit shortfalls or insufficient evidence. Evidence coverage adds the weights of criteria with an assessed outcome. Missing criteria stay visible separately. The output retains the job ID, rubric version, provider, and configured model.
- `jobinja/openai_provider.py` calls the OpenAI Responses API with strict structured output and response storage disabled. Provider and validation failures surface as an evaluation error for review or retry.
- `requirements.txt` adds Pydantic and the OpenAI SDK. `tests/test_evaluation.py` uses synthetic rubrics and provider doubles. The README documents usage and scoring.

## Acceptance and tests

Ran `python -m pip check` and `python -m pytest -q`. Dependency checks passed. All 27 tests passed, including 11 M1 extraction tests and 16 M2 tests. The same resume produced different scores for two job rubrics. Tests checked the score bounds, missing evidence versus explicit shortfalls, malformed responses, Persian output shape, quotes, and the mocked OpenAI request.

## Limitations and handoff

The Persian sentence check is heuristic. Quote matching verifies presence in the resume. HR still checks whether the evidence supports the interpretation. Contact masking is limited to common email and Iranian mobile patterns. Review any data sent to the provider and obtain Bontech approval before using live CVs.

The OpenAI adapter was verified with a mocked client. A live call was unrun because the environment has no configured OpenAI API key.

Branch `feat/m2-ai-evaluation` starts from `08a5950`, the merge of M1 into main. The closure report records the final SHA and remote verification. M3 can use the validated result to persist evaluation metadata and retry failed stages.

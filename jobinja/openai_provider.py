"""OpenAI Responses API adapter for rubric assessments."""

from openai import APIError, OpenAI

from jobinja.evaluation import EvaluationError, ProviderAssessment


class OpenAIEvaluationProvider:
    name = "openai"

    def __init__(self, model: str, *, client: OpenAI | None = None) -> None:
        self.model = model
        self._client = client if client is not None else OpenAI(timeout=30.0)

    def assess(self, instructions: str, input_json: str) -> str:
        try:
            response = self._client.responses.create(
                model=self.model,
                instructions=instructions,
                input=input_json,
                store=False,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "resume_assessment",
                        "strict": True,
                        "schema": ProviderAssessment.model_json_schema(),
                    }
                },
            )
        except APIError:
            raise EvaluationError("The OpenAI assessment request failed.") from None
        if response.status != "completed" or not response.output_text:
            raise EvaluationError("OpenAI returned no complete assessment.")
        return response.output_text

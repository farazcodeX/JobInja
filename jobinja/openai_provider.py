"""OpenAI Responses API adapter for rubric assessments."""

try:
    from openai import APIError, OpenAI
except ImportError:  # Keep non-OpenAI workflows importable when the optional SDK is absent.
    class APIError(Exception):
        pass
    OpenAI = None

from jobinja.evaluation import EvaluationError, ProviderAssessment, ProviderRequestError


class OpenAIEvaluationProvider:
    name = "openai"

    def __init__(self, model: str, *, client=None) -> None:
        self.model = model
        if client is not None:
            self._client = client
        elif OpenAI is not None:
            self._client = OpenAI(timeout=30.0)
        else:
            raise EvaluationError("Install the pinned OpenAI SDK before enabling OpenAI evaluation.")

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
        except APIError as error:
            raise ProviderRequestError("OpenAI", getattr(error, "status_code", None)) from None
        if response.status != "completed" or not response.output_text:
            raise EvaluationError("OpenAI returned no complete assessment.")
        return response.output_text

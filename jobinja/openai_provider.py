"""OpenAI Responses API adapter for rubric assessments."""

try:
    from openai import APIError, OpenAI
except ImportError:  # Keep non-OpenAI workflows importable when the optional SDK is absent.
    class APIError(Exception):
        pass
    OpenAI = None

from pydantic import ValidationError

from jobinja.evaluation import EvaluationError, ProviderAssessment, ProviderRequestError, check_request_authorization


class OpenAIEvaluationProvider:
    name = "openai"

    def __init__(self, model: str, *, client=None) -> None:
        self.model = model
        if client is not None:
            self._client = client
        elif OpenAI is not None:
            # Explicit workflow retries must pass the approval gate again.
            self._client = OpenAI(timeout=30.0, max_retries=0)
        else:
            raise EvaluationError("Install the pinned OpenAI SDK before enabling OpenAI evaluation.")

    def assess(self, instructions: str, input_json: str) -> str:
        check_request_authorization()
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
        try:
            text = response.output_text
            if response.status != "completed" or not isinstance(text, str) or not text:
                raise ValueError()
            if len(text.encode("utf-8")) > 1_000_000:
                raise ValueError()
            return ProviderAssessment.model_validate_json(text).model_dump_json()
        except (AttributeError, TypeError, ValueError, ValidationError):
            raise EvaluationError("OpenAI returned no complete assessment or an invalid response.") from None

"""Gemini structured generation. Scoring remains in jobinja.evaluation."""
import http.client
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from jobinja.evaluation import EvaluationError, ProviderAssessment


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class GeminiProvider:
    name = "gemini"

    def __init__(self, model):
        self.model = model
        self._key = os.getenv("GEMINI_API_KEY")
        if not self._key or not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
            raise EvaluationError("Configure Gemini model and key.")
        self._client = build_opener(NoRedirect())

    def assess(self, instructions, input_json):
        payload = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": input_json}]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "responseJsonSchema": ProviderAssessment.model_json_schema()},
        }
        request = Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key},
        )
        for attempt in range(2):
            try:
                with self._client.open(request, timeout=30) as response:
                    candidate = json.loads(response.read(1_000_001))["candidates"][0]
                if candidate["finishReason"] != "STOP":
                    break
                parts = candidate["content"]["parts"]
                text = "".join(p["text"] for p in parts if not p.get("thought"))
                return ProviderAssessment.model_validate_json(text).model_dump_json()
            except HTTPError as error:
                error.close()
                if error.code not in (429, 500, 502, 503, 504):
                    break
            except (OSError, http.client.HTTPException):
                pass
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                break
            if not attempt:
                time.sleep(1)
        raise EvaluationError("Gemini request failed or returned an invalid assessment.")

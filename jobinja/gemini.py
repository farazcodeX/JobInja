"""Gemini structured generation with privacy-scoped, version-aware response caching."""

import hashlib
import http.client
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from threading import RLock
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import ValidationError

from jobinja.evaluation import EvaluationError, ProviderAssessment, ProviderRequestError, check_request_authorization
from jobinja.private_directory import private_directory


logger = logging.getLogger(__name__)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class GeminiProvider:
    name = "gemini"

    def __init__(self, model):
        self.model = model
        self._key = os.getenv("GEMINI_API_KEY")
        if not self._key or not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
            raise EvaluationError("Configure Gemini model and key.")
        self._client = build_opener(NoRedirect())
        self.last_usage = {"prompt_tokens": None, "output_tokens": None, "total_tokens": None}
        self.request_count = 0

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
        self.last_usage = {"prompt_tokens": None, "output_tokens": None, "total_tokens": None}
        started = time.monotonic()
        for attempt in range(2):
            check_request_authorization()
            delay = 1
            try:
                with self._client.open(request, timeout=30) as response:
                    http_status = getattr(response, "status", None)
                    raw = response.read(1_000_001)
                    if len(raw) > 1_000_000:
                        raise ValueError("Provider response exceeds limit.")
                    response_data = json.loads(raw)
                candidate = response_data["candidates"][0]
                usage = response_data.get("usageMetadata", {})
                self.last_usage = {
                    "prompt_tokens": usage.get("promptTokenCount"),
                    "output_tokens": usage.get("candidatesTokenCount"),
                    "total_tokens": usage.get("totalTokenCount"),
                }
                if candidate["finishReason"] != "STOP":
                    break
                parts = candidate["content"]["parts"]
                text = "".join(part["text"] for part in parts if not part.get("thought"))
                validated = ProviderAssessment.model_validate_json(text).model_dump_json()
                self.request_count += 1
                logger.info(
                    "gemini_request_completed model=%s http_status=%s duration_ms=%d prompt_tokens=%s output_tokens=%s total_tokens=%s",
                    self.model, http_status, int((time.monotonic() - started) * 1000),
                    self.last_usage["prompt_tokens"], self.last_usage["output_tokens"],
                    self.last_usage["total_tokens"],
                )
                return validated
            except HTTPError as error:
                logger.warning("gemini_request_http_error model=%s http_status=%s duration_ms=%d",
                               self.model, error.code, int((time.monotonic() - started) * 1000))
                retry_after = error.headers.get("Retry-After") if error.headers else None
                error.close()
                # Never ignore a longer server-directed retry delay. A later
                # explicit retry is safer than blocking or hammering a quota.
                if retry_after is not None:
                    if not retry_after.isascii() or not retry_after.isdecimal() or len(retry_after) > 2:
                        raise ProviderRequestError("Gemini", error.code) from None
                    delay = max(1, int(retry_after))
                    if delay > 5:
                        raise ProviderRequestError("Gemini", error.code) from None
                if attempt or error.code not in (429, 500, 502, 503, 504):
                    raise ProviderRequestError("Gemini", error.code) from None
            except (OSError, http.client.HTTPException) as error:
                logger.warning("gemini_request_transport_error model=%s error_type=%s duration_ms=%d",
                               self.model, type(error).__name__, int((time.monotonic() - started) * 1000))
                if attempt:
                    raise ProviderRequestError("Gemini") from None
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, ValidationError):
                break
            if not attempt:
                time.sleep(delay)
        logger.warning("gemini_request_failed model=%s duration_ms=%d", self.model,
                       int((time.monotonic() - started) * 1000))
        raise EvaluationError("Gemini request failed or returned an invalid assessment.")


class CachedEvaluationProvider:
    """Cache validated assessments by employer scope, CV, rubric, prompt, and model.

    Only hashes of request inputs are persisted. Assessment output is private HR data
    and therefore remains in the configured private data directory.
    """

    def __init__(self, provider, path: str | Path, *, max_entries: int = 1000):
        self.provider = provider
        configured_path = Path(os.path.abspath(os.fspath(path)))
        try:
            cache_directory = private_directory(configured_path.parent)
        except ValueError:
            raise EvaluationError("The Gemini cache must be stored in a private, non-redirected directory.") from None
        self.path = cache_directory / configured_path.name
        self.max_entries = max(1, int(max_entries))
        self._lock = RLock()
        self._provider_calls = 0
        if self.path.is_symlink() or self.path.is_junction():
            raise EvaluationError("The Gemini cache path must not be redirected.")
        with self._connection() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS assessments ("
                "cache_key TEXT PRIMARY KEY, created_at REAL NOT NULL, "
                "response_json TEXT NOT NULL, usage_json TEXT NOT NULL)"
            )
        if os.name == "posix":
            self.path.chmod(0o600)

    @property
    def name(self):
        return self.provider.name

    @property
    def model(self):
        return self.provider.model

    @property
    def last_usage(self):
        return getattr(self.provider, "last_usage", {})

    @property
    def request_count(self):
        return getattr(self.provider, "request_count", 0)

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    @contextmanager
    def _connection(self):
        connection = None
        try:
            connection = self._connect()
            yield connection
            connection.commit()
        except sqlite3.Error:
            if connection is not None:
                with suppress(sqlite3.Error):
                    connection.rollback()
            raise EvaluationError("Assessment cache is temporarily unavailable; review or retry.") from None
        except BaseException:
            if connection is not None:
                with suppress(sqlite3.Error):
                    connection.rollback()
            raise
        finally:
            if connection is not None:
                connection.close()

    def _key(self, instructions: str, input_json: str, cache_scope: str) -> str:
        material = {
            "schema": 1,
            "scope": cache_scope,
            "provider": self.name,
            "model": self.model,
            "instructions_sha256": hashlib.sha256(instructions.encode("utf-8")).hexdigest(),
            "input_sha256": hashlib.sha256(input_json.encode("utf-8")).hexdigest(),
        }
        return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def assess(self, instructions, input_json):
        # No employer scope means no cache: never share results across unknown tenants.
        return self.provider.assess(instructions, input_json)

    def assess_for_scope(self, instructions, input_json, *, cache_scope: str | None, validate=None):
        if not isinstance(cache_scope, str) or not cache_scope.strip():
            return self.provider.assess(instructions, input_json)
        key = self._key(instructions, input_json, cache_scope)
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT response_json FROM assessments WHERE cache_key = ?", (key,)
            ).fetchone()
            if row:
                try:
                    assessment = ProviderAssessment.model_validate_json(row[0])
                    if validate is not None:
                        validate(assessment)
                    validated = assessment.model_dump_json()
                except (ValidationError, EvaluationError):
                    connection.execute("DELETE FROM assessments WHERE cache_key = ?", (key,))
                else:
                    logger.info("gemini_assessment_cache_hit model=%s", self.model)
                    return validated

        response = self.provider.assess(instructions, input_json)
        self._provider_calls += 1
        try:
            assessment = ProviderAssessment.model_validate_json(response)
            if validate is not None:
                validate(assessment)
            validated = assessment.model_dump_json()
        except ValidationError:
            raise EvaluationError("Invalid assessment response. Review or retry the evaluation.") from None
        check_request_authorization()
        usage = getattr(self.provider, "last_usage", {}) or {}
        with self._lock, self._connection() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO assessments(cache_key, created_at, response_json, usage_json) "
                "VALUES (?, ?, ?, ?)",
                (key, time.time(), validated, json.dumps(usage, sort_keys=True)),
            )
            connection.execute(
                "DELETE FROM assessments WHERE cache_key IN ("
                "SELECT cache_key FROM assessments ORDER BY created_at DESC LIMIT -1 OFFSET ?) ",
                (self.max_entries,),
            )
        logger.info("gemini_assessment_cache_miss model=%s", self.model)
        return validated

    def cache_stats(self) -> dict:
        with self._connection() as connection:
            count = connection.execute("SELECT COUNT(*) FROM assessments").fetchone()[0]
        return {"entries": count, "max_entries": self.max_entries, "provider_requests": self._provider_calls}

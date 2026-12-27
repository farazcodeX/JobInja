import io
import json
import os
from unittest.mock import Mock
from urllib.error import HTTPError

from docx import Document
import pytest

from jobinja.evaluation import Criterion, EvaluationError, JobRubric, evaluate_resume
from jobinja.gemini import GeminiProvider
from jobinja.resume import ExtractionStatus, extract_resume

TEXT = "Built Python reports."
RUBRIC = JobRubric(job_id="one", version="1", description="Python reporting",
                   criteria=(Criterion(id="python", requirement="Python", weight=100),))


def response(text):
    return io.BytesIO(json.dumps({"candidates": [{"finishReason": "STOP",
        "content": {"parts": [{"text": text}]}}]}).encode())


def test_request_and_retry(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setattr("jobinja.gemini.time.sleep", lambda _: None)
    provider = GeminiProvider("fixture")
    answer = dict(summary_fa="متقاضی گزارش ساخته است. تجربه پایتون دارد.",
                  score_reason_fa="تجربه مرتبط دارد.",
                  criteria=[dict(criterion_id="python", status="met", evidence=TEXT)])
    provider._client.open = Mock(side_effect=[
        HTTPError("", 429, "", {}, None), response(json.dumps(answer))])
    result = evaluate_resume(TEXT, RUBRIC, provider)
    assert result.score == 100 and result.job_id == "one"
    request = provider._client.open.call_args.args[0]
    payload = json.loads(json.loads(request.data)["contents"][0]["parts"][0]["text"])
    assert payload == {"resume_text": TEXT, "job_rubric": RUBRIC.model_dump(mode="json")}


@pytest.mark.parametrize("failure", [TimeoutError(), "{}", "bad JSON"])
def test_invalid(monkeypatch, failure):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setattr("jobinja.gemini.time.sleep", lambda _: None)
    provider = GeminiProvider("fixture")
    provider._client.open = Mock(side_effect=[failure] * 2 if isinstance(failure, Exception)
                                 else [response(failure)])
    with pytest.raises(EvaluationError):
        evaluate_resume(TEXT, RUBRIC, provider)


@pytest.mark.parametrize("provider_name", ["gemini", "openai"])
def test_live(tmp_path, provider_name):
    if os.getenv(f"JOBINJA_TEST_LIVE_{provider_name.upper()}") != "1":
        pytest.skip(f"opt-in real {provider_name} request")
    original_text = "در یک پروژه آزمایشی، گزارش‌های هفتگی فروش را با پایتون ساختم."
    original = tmp_path / "synthetic-cv.docx"
    document = Document()
    document.add_paragraph(original_text)
    document.save(original)
    extraction = extract_resume(original)
    assert extraction.status == ExtractionStatus.EXTRACTED
    assert extraction.text.strip() == original_text
    from jobinja.openai_provider import OpenAIEvaluationProvider
    model = os.environ[f"JOBINJA_{provider_name.upper()}_MODEL"]
    provider = (GeminiProvider if provider_name == "gemini" else OpenAIEvaluationProvider)(model)
    rubric = JobRubric(
        job_id="synthetic-reporting", version="live-fixture-1",
        description="تهیه گزارش هفتگی با پایتون و داشتن مدرک رسمی حسابداری",
        criteria=(
            Criterion(id="reporting", requirement="تهیه گزارش هفتگی با پایتون", weight=70),
            Criterion(id="certificate", requirement="مدرک رسمی حسابداری", weight=30),
        ),
    )
    result = evaluate_resume(extraction.text, rubric, provider)
    assert result.job_id == rubric.job_id and result.provider == provider_name and result.model == model
    assert result.rubric_version == rubric.version and 1 <= result.score <= 100
    supported, missing = result.criteria
    assert supported.status == "met" and supported.evidence in original_text
    assert missing.status == "insufficient_evidence" and not missing.evidence
    assert result.missing_criterion_ids == ("certificate",)


def test_scoped_cache_reuses_only_exact_cv_rubric_prompt_and_model(tmp_path):
    from jobinja.gemini import CachedEvaluationProvider

    answer = json.dumps({
        "summary_fa": "متقاضی گزارش ساخته است. تجربه پایتون دارد.",
        "score_reason_fa": "تجربه مرتبط دارد.",
        "criteria": [{"criterion_id": "python", "status": "met", "evidence": TEXT}],
    }, ensure_ascii=False)

    class CountingProvider:
        name = "gemini"
        model = "fixture-model"

        def __init__(self):
            self.calls = 0
            self.last_usage = {"prompt_tokens": 120, "output_tokens": 80, "total_tokens": 200}

        def assess(self, instructions, input_json):
            self.calls += 1
            return answer

    raw = CountingProvider()
    provider = CachedEvaluationProvider(raw, tmp_path / "private-cache.sqlite3", max_entries=5)
    resume_input = TEXT + " Additional synthetic work history and details."
    first = evaluate_resume(resume_input, RUBRIC, provider, cache_scope="jobinja:employer-one")
    second = evaluate_resume(resume_input, RUBRIC, provider, cache_scope="jobinja:employer-one")
    assert first == second
    assert raw.calls == 1
    assert provider.cache_stats()["entries"] == 1
    assert provider.cache_stats()["provider_requests"] == 1

    # A different employer, rubric version, prompt, or model cannot reuse this entry.
    evaluate_resume(TEXT, RUBRIC, provider, cache_scope="jobinja:employer-two")
    changed_rubric = RUBRIC.model_copy(update={"version": "2"})
    evaluate_resume(TEXT, changed_rubric, provider, cache_scope="jobinja:employer-one")
    provider.assess_for_scope("new prompt version", json.dumps({"resume_text": resume_input}),
                              cache_scope="jobinja:employer-one")
    evaluate_resume(resume_input + " Worked for two years.", RUBRIC, provider,
                    cache_scope="jobinja:employer-one")
    assert raw.calls == 5

    changed_model_raw = CountingProvider()
    changed_model_raw.model = "another-model"
    changed_model = CachedEvaluationProvider(changed_model_raw, tmp_path / "private-cache.sqlite3")
    evaluate_resume(resume_input, RUBRIC, changed_model, cache_scope="jobinja:employer-one")
    assert changed_model_raw.calls == 1
    assert resume_input.encode() not in (tmp_path / "private-cache.sqlite3").read_bytes()


def test_cache_does_not_store_failed_provider_responses(tmp_path):
    from jobinja.gemini import CachedEvaluationProvider

    class FailingProvider:
        name = "gemini"
        model = "fixture-model"

        def assess(self, instructions, input_json):
            raise EvaluationError("synthetic provider failure")

    provider = CachedEvaluationProvider(FailingProvider(), tmp_path / "cache.sqlite3")
    with pytest.raises(EvaluationError, match="synthetic provider failure"):
        provider.assess_for_scope("prompt", "input", cache_scope="employer")
    assert provider.cache_stats()["entries"] == 0


def test_gemini_usage_metadata_is_recorded_without_logging_request_content(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    provider = GeminiProvider("fixture")
    answer = {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps({
            "summary_fa": "متقاضی گزارش ساخته است. تجربه پایتون دارد.",
            "score_reason_fa": "تجربه مرتبط دارد.",
            "criteria": [{"criterion_id": "python", "status": "met", "evidence": TEXT}],
        }, ensure_ascii=False)}]}}],
        "usageMetadata": {"promptTokenCount": 123, "candidatesTokenCount": 45, "totalTokenCount": 168},
    }
    provider._client.open = Mock(return_value=io.BytesIO(json.dumps(answer, ensure_ascii=False).encode()))
    result = evaluate_resume(TEXT, RUBRIC, provider)
    assert result.score == 100
    assert provider.last_usage == {"prompt_tokens": 123, "output_tokens": 45, "total_tokens": 168}
    assert provider.request_count == 1


def test_cache_is_invalidated_when_provider_changes(tmp_path):
    from jobinja.gemini import CachedEvaluationProvider

    answer = json.dumps({
        "summary_fa": "متقاضی گزارش ساخته است. تجربه پایتون دارد.",
        "score_reason_fa": "تجربه مرتبط دارد.",
        "criteria": [{"criterion_id": "python", "status": "met", "evidence": TEXT}],
    }, ensure_ascii=False)

    class CountingProvider:
        model = "fixture-model"

        def __init__(self, name):
            self.name = name
            self.calls = 0

        def assess(self, instructions, input_json):
            self.calls += 1
            return answer

    cache_path = tmp_path / "provider-cache.sqlite3"
    first_raw = CountingProvider("provider-one")
    second_raw = CountingProvider("provider-two")
    first = CachedEvaluationProvider(first_raw, cache_path)
    second = CachedEvaluationProvider(second_raw, cache_path)
    first.assess_for_scope("same prompt", "same input", cache_scope="employer")
    second.assess_for_scope("same prompt", "same input", cache_scope="employer")
    assert first_raw.calls == 1
    assert second_raw.calls == 1


def test_gemini_cache_rejects_redirected_parent_directory(tmp_path):
    from jobinja.gemini import CachedEvaluationProvider

    outside = tmp_path / "outside"
    outside.mkdir()
    redirected = tmp_path / "cache-link"
    try:
        redirected.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this platform.")

    class CountingProvider:
        name = "gemini"
        model = "fixture-model"

        def assess(self, instructions, input_json):
            raise AssertionError("The provider must not be called.")

    with pytest.raises(EvaluationError, match="private, non-redirected"):
        CachedEvaluationProvider(CountingProvider(), redirected / "cache.sqlite3")
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize(("status", "reason", "attempts"), [
    (400, "request or model", 1), (401, "authentication", 1),
    (403, "access denied", 1), (404, "model or endpoint", 1),
    (429, "rate or quota", 2), (503, "service or connection", 2),
])
def test_provider_failure_diagnostics(monkeypatch, status, reason, attempts):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setattr("jobinja.gemini.time.sleep", lambda _: None)
    provider = GeminiProvider("fixture")
    provider._client.open = Mock(side_effect=HTTPError("", status, "private detail", {}, None))
    with pytest.raises(EvaluationError, match=reason) as failure:
        provider.assess("synthetic", "{}")
    assert "private detail" not in str(failure.value)
    assert provider._client.open.call_count == attempts


def test_invalid_evidence_is_not_cached_and_retry_can_succeed(tmp_path):
    from jobinja.gemini import CachedEvaluationProvider

    answer = dict(summary_fa="متقاضی گزارش ساخته است. تجربه پایتون دارد.",
                  score_reason_fa="تجربه مرتبط دارد.",
                  criteria=[dict(criterion_id="python", status="met", evidence="invented evidence")])

    class Provider:
        name, model = "gemini", "fixture"
        assess = Mock(side_effect=[json.dumps(answer), json.dumps(answer | {
            "criteria": [dict(criterion_id="python", status="met", evidence=TEXT)]})])

    raw = Provider()
    provider = CachedEvaluationProvider(raw, tmp_path / "cache.sqlite3")
    with pytest.raises(EvaluationError, match="must appear"):
        evaluate_resume(TEXT, RUBRIC, provider, cache_scope="synthetic")
    assert provider.cache_stats()["entries"] == 0
    assert evaluate_resume(TEXT, RUBRIC, provider, cache_scope="synthetic").score == 100
    assert raw.assess.call_count == 2


def test_retry_after_large_quota_delay_does_not_retry(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    provider = GeminiProvider("fixture")
    provider._client.open = Mock(side_effect=HTTPError("", 429, "", {"Retry-After": "120"}, None))
    with pytest.raises(EvaluationError, match="quota"):
        provider.assess("rules", "{}")
    assert provider._client.open.call_count == 1


def test_oversized_provider_response_is_rejected(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    provider = GeminiProvider("fixture")
    provider._client.open = Mock(return_value=io.BytesIO(b" " * 1_000_001))
    with pytest.raises(EvaluationError, match="invalid assessment"):
        provider.assess("rules", "{}")
    assert provider._client.open.call_count == 1


def test_corrupt_cache_fails_closed_without_provider_request(tmp_path):
    from jobinja.gemini import CachedEvaluationProvider

    class Provider:
        name, model = "gemini", "fixture"
        assess = Mock(side_effect=AssertionError("Must not call provider when cache is corrupt."))

    raw = Provider()
    path = tmp_path / "cache.sqlite3"
    path.write_bytes(b"synthetic corrupt database")
    with pytest.raises(EvaluationError, match="cache is temporarily unavailable") as failure:
        CachedEvaluationProvider(raw, path)
    assert str(path) not in str(failure.value)
    raw.assess.assert_not_called()

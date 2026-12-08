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


@pytest.mark.skipif(os.getenv("JOBINJA_TEST_LIVE_GEMINI") != "1", reason="opt-in real Gemini request")
def test_live(tmp_path):
    original_text = "در یک پروژه آزمایشی، گزارش‌های هفتگی فروش را با پایتون ساختم."
    original = tmp_path / "synthetic-cv.docx"
    document = Document()
    document.add_paragraph(original_text)
    document.save(original)
    extraction = extract_resume(original)
    assert extraction.status == ExtractionStatus.EXTRACTED
    assert extraction.text.strip() == original_text
    provider = GeminiProvider(os.environ["JOBINJA_GEMINI_MODEL"])
    rubric = JobRubric(
        job_id="synthetic-reporting", version="live-fixture-1",
        description="تهیه گزارش هفتگی با پایتون و داشتن مدرک رسمی حسابداری",
        criteria=(
            Criterion(id="reporting", requirement="تهیه گزارش هفتگی با پایتون", weight=70),
            Criterion(id="certificate", requirement="مدرک رسمی حسابداری", weight=30),
        ),
    )
    result = evaluate_resume(extraction.text, rubric, provider)
    assert result.job_id == rubric.job_id and result.provider == "gemini"
    assert result.rubric_version == rubric.version and result.score == 70
    supported, missing = result.criteria
    assert supported.status == "met" and supported.evidence in original_text
    assert missing.status == "insufficient_evidence" and not missing.evidence
    assert result.missing_criterion_ids == ("certificate",)

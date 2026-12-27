"""Measure local Flask requests and XLSX export using synthetic records only."""
import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import statistics
import tempfile
import time
import tracemalloc

from jobinja.api import create_app
from jobinja.reporting import export_report
from jobinja.storage import Application, ApplicationRecord, write_json


def measure(count, repeats):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "data"
        app = create_app(dict(DATA_DIR=root, API_TOKEN="synthetic-benchmark", EMPLOYER_ID=None,
                              MANIFEST=None, EMPLOYER_CONTRACT=None, BROWSER_STATE=None,
                              GEMINI_MODEL=None, OPENAI_MODEL=None, RUBRIC_APPROVALS=None))
        records = [ApplicationRecord(application=Application(source="fixture", job_id=str(i % 20),
                    application_id=str(i), candidate_name=f"Synthetic {i:06d}", job_title=f"Role {i % 20}",
                    job_description=None, applied_at=datetime(2026, 12, 27, tzinfo=UTC))) for i in range(count)]
        write_json(root / "applications.json", {"version": 2, "records": [r.model_dump(mode="json") for r in records]})
        client = app.test_client()
        headers = {"Authorization": "Bearer synthetic-benchmark"}
        result = {"rows": count}
        for path in ("/api/dashboard", "/api/applications?limit=100&offset=0", "/api/jobs"):
            def request():
                response = client.get(path, headers=headers)
                assert response.status_code == 200
                return response
            request()
            samples = []
            for _ in range(repeats):
                started = time.perf_counter()
                response = request()
                samples.append((time.perf_counter() - started) * 1000)
            tracemalloc.start()
            request()
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            result[path] = {"median_ms": round(statistics.median(samples), 2),
                            "p95_ms": round(sorted(samples)[max(0, (95 * len(samples) + 99) // 100 - 1)], 2),
                            "response_bytes": len(response.data), "python_peak_mib": round(peak / 1024**2, 2)}
        started = time.perf_counter()
        report = export_report(records, root / "benchmark.xlsx", resume_root=root / "resumes")
        result["xlsx"] = {"elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                          "bytes": report.stat().st_size}
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", nargs="+", type=int, default=[100, 500, 1000, 5000])
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args()
    if args.repeats < 1 or min(args.rows) < 1:
        parser.error("positive row counts and repetitions required")
    for count in args.rows:
        print(json.dumps(measure(count, args.repeats)), flush=True)

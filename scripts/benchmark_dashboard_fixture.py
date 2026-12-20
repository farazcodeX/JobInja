"""Measure the existing dashboard against a local synthetic API fixture.

This is a front-end smoke/latency baseline, not a Flask or production API benchmark.
It uses no applicant data and never calls the scan-start endpoint.
"""

from __future__ import annotations

import argparse
import json
from importlib.metadata import version
from pathlib import Path
import re
import statistics
import time

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
TOKEN = "fixture-token"


def synthetic_applications(count: int) -> list[dict]:
    jobs = ("Synthetic Engineer", "Synthetic Analyst", "Synthetic Operator", "Synthetic Developer")
    statuses = ("exported", "evaluated", "downloaded", "needs_review")
    return [
        {
            "id": f"synthetic-{index:06d}",
            "candidate_name": f"Synthetic Applicant {index:06d}",
            "job_title": jobs[index % len(jobs)],
            "score": float(index % 101) if index % 5 else None,
            "status": statuses[index % len(statuses)],
            "evaluation_status": "completed" if index % 5 else "pending",
            "applied_at": "2026-12-01T10:00:00+00:00",
            "resume_available": False,
        }
        for index in range(count)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=5000)
    parser.add_argument("--chromium", default="/usr/bin/chromium")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.rows < 1 or args.repeats < 1:
        parser.error("--rows and --repeats must be positive")

    rows = synthetic_applications(args.rows)
    html = (ROOT / "jobinja/templates/dashboard.html").read_text(encoding="utf-8")
    html = re.sub(r"<link[^>]+dashboard\.css[^>]*>", "", html)
    html = re.sub(r"<script[^>]+dashboard\.js[^>]*></script>", "", html)
    css = (ROOT / "jobinja/static/dashboard.css").read_text(encoding="utf-8")
    js = (ROOT / "jobinja/static/dashboard.js").read_text(encoding="utf-8")
    fixture_rows = json.dumps(rows, separators=(",", ":"), ensure_ascii=False)
    init_script = r"""
      (() => {
        const rows = __ROWS__;
        window.__fixtureMetrics = {requests: [], scanStartRequests: 0};
        window.fetch = async (input, options = {}) => {
          const started = performance.now();
          const url = new URL(String(input), 'http://fixture.local/');
          const method = String(options.method || 'GET').toUpperCase();
          let payload = null;
          if (options.headers?.Authorization !== 'Bearer fixture-token') {
            payload = {error: 'unauthorized'};
          } else if (url.pathname === '/api/dashboard') {
            payload = {
              total_applications: rows.length,
              analyzed_applications: rows.length - Math.floor(rows.length / 5),
              new_applications: 0, pending_applications: Math.floor(rows.length / 5),
              average_score: 50, statuses: {exported: rows.length}
            };
          } else if (url.pathname === '/api/applications') {
            const params = url.searchParams;
            const q = (params.get('q') || '').toLocaleLowerCase();
            const job = (params.get('job_title') || '').toLocaleLowerCase();
            const status = params.get('status') || '';
            const selected = rows.filter(row => row.candidate_name.toLocaleLowerCase().includes(q)
              && row.job_title.toLocaleLowerCase().includes(job)
              && (!status || row.status === status));
            const sort = params.get('sort');
            if (sort === 'score_asc' || sort === 'score_desc') {
              selected.sort((a, b) => {
                const av = a.score == null ? Number.POSITIVE_INFINITY : a.score;
                const bv = b.score == null ? Number.POSITIVE_INFINITY : b.score;
                return sort === 'score_asc' ? av - bv : bv - av;
              });
            }
            const limit = Math.min(100, Math.max(1, Number(params.get('limit') || 50)));
            const offset = Math.max(0, Number(params.get('offset') || 0));
            payload = {
              applications: selected.slice(offset, offset + limit), total: selected.length,
              limit, offset, has_more: offset + limit < selected.length,
              job_titles: [...new Set(rows.map(row => row.job_title))].sort()
            };
          } else if (url.pathname === '/api/scan/status') {
            payload = {status: 'idle'};
          } else if (url.pathname === '/api/scans') {
            payload = {scans: []};
          } else if (url.pathname === '/api/scan') {
            window.__fixtureMetrics.scanStartRequests++;
            payload = {error: 'scan start is disabled in this fixture'};
          } else if (url.pathname === '/api/export' && method === 'HEAD') {
            payload = null;
          } else {
            payload = {error: 'not found'};
          }
          const body = method === 'HEAD' || payload === null ? null : JSON.stringify(payload);
          const bytes = body === null ? 0 : new TextEncoder().encode(body).length;
          const elapsed = performance.now() - started;
          window.__fixtureMetrics.requests.push({method, path: url.pathname, bytes, elapsed_ms: elapsed});
          return new Response(body, {status: payload?.error === 'unauthorized' ? 401 : 200,
            headers: {'Content-Type': 'application/json'}});
        };
      })();
    """.replace("__ROWS__", fixture_rows)

    results = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, executable_path=args.chromium, args=["--no-sandbox"],
        )
        try:
            for width, height in ((1440, 900), (768, 1024), (390, 844)):
                samples = []
                for _ in range(args.repeats):
                    page = browser.new_page(viewport={"width": width, "height": height})
                    started = time.perf_counter()
                    page.set_content(html, wait_until="domcontentloaded")
                    page.evaluate(init_script)
                    page.add_style_tag(content=css)
                    page.add_script_tag(content=js)
                    page.locator("#token").fill(TOKEN)
                    page.locator("#login button").click()
                    page.locator("#workspace").wait_for(state="visible")
                    page.locator("#applicant-rows tr").first.wait_for(state="attached")
                    ready_ms = (time.perf_counter() - started) * 1000
                    layout = page.evaluate("({viewport: innerWidth, document: document.documentElement.scrollWidth})")
                    metrics = page.evaluate("window.__fixtureMetrics")
                    api_requests = [row for row in metrics["requests"] if row["path"].startswith("/api/")]
                    samples.append({
                        "viewport": f"{width}x{height}",
                        "dashboard_ready_ms": round(ready_ms, 2),
                        "api_request_count": len(api_requests),
                        "api_payload_bytes": {row["path"]: row["bytes"] for row in api_requests},
                        "api_fixture_handler_ms": {row["path"]: round(row["elapsed_ms"], 3) for row in api_requests},
                        "horizontal_overflow_px": max(0, layout["document"] - layout["viewport"]),
                        "rendered_rows": page.locator("#applicant-rows tr").count(),
                        "scan_start_requests": metrics["scanStartRequests"],
                    })
                    page.close()
                results.append({
                    "viewport": f"{width}x{height}",
                    "repeats": args.repeats,
                    "dashboard_ready_ms_median": round(statistics.median(x["dashboard_ready_ms"] for x in samples), 2),
                    "dashboard_ready_ms_samples": [x["dashboard_ready_ms"] for x in samples],
                    "api_request_count": samples[-1]["api_request_count"],
                    "api_payload_bytes": samples[-1]["api_payload_bytes"],
                    "api_fixture_handler_ms_median": {
                        key: round(statistics.median(x["api_fixture_handler_ms"][key] for x in samples), 3)
                        for key in samples[-1]["api_fixture_handler_ms"]
                    },
                    "horizontal_overflow_px": max(x["horizontal_overflow_px"] for x in samples),
                    "rendered_rows": samples[-1]["rendered_rows"],
                    "scan_start_requests": sum(x["scan_start_requests"] for x in samples),
                })
        finally:
            browser.close()

    print(json.dumps({
        "kind": "synthetic_frontend_fixture_only",
        "production_api_benchmark": False,
        "synthetic_total_rows": args.rows,
        "page_limit": 50,
        "python": __import__("sys").version.split()[0],
        "playwright": version("playwright"),
        "browser_executable": args.chromium,
        "results": results,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

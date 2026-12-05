# M0 Project discovery

M0 establishes the development base, checks the toolchain, and records the Jobinja integration decision. It adds planning documents only. M1 can proceed with synthetic CVs while Bontech confirms live access.

## Repository and checks

| Check | Result |
| --- | --- |
| Starting checkout | Clean `work` branch at `35bfc3219f4ce59ddf1e9935c70a25ab789679bb`, with only README.md tracked |
| GitHub | Verified the origin as `farazcodeX/JobInja` and fetched the matching remote main commit |
| Milestone branch | `feat/m0-project-discovery`, created from that fetched commit |
| Python tooling | Python 3.12.14. Flask, PyMuPDF, python-docx, OpenAI SDK, Pydantic, openpyxl, Playwright, and pytest installed in a temporary venv. Imports and pip check passed. |
| Browser | Playwright launched system Chromium and verified a local page title |
| n8n | CLI absent. Workflow import and HTTP integration are deferred to M8. |
| Jobinja | HTTPS CONNECT returned 403 from the cloud proxy for both tested hosts. No login, application retrieval, or CV download was tested. |

No project dependencies were added. M1 will declare its document processing and test dependencies. Application tests begin with that milestone.

## Jobinja feasibility

Prefer a supported employer API or ATS integration, then an authorized export. Consider Playwright if Bontech and Jobinja permit employer-panel automation. Public repository searches turned up community crawlers and an employer-panel tool that explicitly identifies itself as unofficial. That establishes neither official support nor Bontech access. [Community employer-panel project](https://github.com/saeedsepehr/jobinja-employer-mcp)

Ask Bontech or Jobinja support to confirm supported access, export fields, and permitted automation. Before an authorized live smoke test, rotate the password supplied in the brief, provision the replacement securely, and confirm the required network destinations. The public and employer hosts tested were `jobinja.ir` and `panel.jobinja.ir`. Confirm whether viewing or downloading changes application status before using an active application. Use a test posting or authorized test record to verify posting and application IDs, job description association, file formats, and original download. Keep PDF and DOCX as the initial planned formats. Actual live formats and status behavior remain open.

## Deliverables and acceptance

- This report records the repository, tooling, integration evidence, and outstanding dependencies.
- [Architecture](../ARCHITECTURE.md) defines the lightweight processing and deployment boundaries.
- [Roadmap](../ROADMAP.md) records milestone branches, acceptance checks, and review handoffs.

Planning and toolchain acceptance are met. Live feasibility remains conditional on network access, authorization, and Jobinja's supported options. The closure report records the final commit and verified remote push. Next milestone after review is M1, PDF and DOCX extraction with synthetic fixtures.

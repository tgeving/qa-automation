# jobtracker-qa-automation

An AI-driven multi-agent QA orchestration and test automation repository built for the **JobFinder Application Tracker** (`jobtracker-backend` and `jobtracker-frontend`).

## Architecture Overview
This repository implements a stateful multi-agent workflow coordinated by a central **QA Master** orchestrator with mandatory **Human-in-the-Loop** review gates:
- **QA Master:** Enforces repository conventions, routes tasks across agents, and monitors GitHub Actions CI/CD pipelines.
- **PRD Agent:** Validates feature specifications against templates, KBAs, database migrations, and dependency requirements.
- **BE & FE Dev Agents:** Analyze repository diffs and FastAPI OpenAPI schemas to generate structured Acceptance Criteria (AC).
- **QA Agent & Sub-Agents:** Triage Acceptance Criteria between automated coverage (**Pytest** API tests and **Playwright** E2E specs) and manual test plans, opening Pull Requests for human review.

## Directory Structure
- `agents/` — Cross-repo conventions (`CONVENTIONS.md`), agent role prompts, and orchestration scripts.
- `tests/api/` — Pytest suites validating FastAPI endpoints and database state transitions.
- `tests/e2e/` — Playwright end-to-end specs validating React/Vite UI workflows.
# Cross-Repo Agent & QA Conventions

## Repositories
- `tgeving/jobtracker-backend` (FastAPI + PostgreSQL)
- `tgeving/jobtracker-frontend` (React + Vite + TypeScript)
- `tgeving/jobtracker-qa-automation` (Pytest + Playwright + Agent Orchestrator)

## Git & PR Standards
- **Branch naming:** `<type>/<short-kebab-description>` (e.g., `test/api-status-filter`, `test/e2e-bucket-counts`).
- **Commit format:** Conventional Commits (`feat:`, `fix:`, `test:`, `ci:`, `docs:`, `chore:`).
- **Human Review Gate:** Agents must NEVER push directly to `main`. All generated or updated tests must be opened as a Pull Request in `jobtracker-qa-automation` with linked Acceptance Criteria.

## Test Automation Rules
- **Backend API (`tests/api/test_*.py`):** Validate HTTP status codes, JSON schemas, and query filters against FastAPI endpoints.
- **Frontend E2E (`tests/e2e/*.spec.ts`):** Use Playwright user-facing locators (`getByRole`, `getByText`, `getByPlaceholder`) over brittle CSS selectors.
- **Retry Cap:** `QA Master` may trigger a maximum of 2 automated fix attempts on a failing CI workflow before escalating to human review.
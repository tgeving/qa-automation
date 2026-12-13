# Master Test Plan — `{{project}}`

> Living test plan maintained automatically by `agents/qa_agent.py` and `agents/subagents/manual_test_subagent.py`. Tracks both **automated** (Pytest API + Playwright E2E) and **manual/exploratory** test coverage across App PRs.

## 1. Scope & Environments
- **Project Key:** `{{project}}`
- **API Base URL:** `http://localhost:8000`
- **UI Base URL:** `http://localhost:5173`
- **Automated Suites:**
  - Backend API: `tests/{{project}}/api/`
  - Frontend E2E: `tests/{{project}}/e2e/`
  - Shared Fixtures/Helpers: `tests/{{project}}/lib/`

## 2. Execution Policy
- **Targeted PR Smoke (`TARGETED_PR_SMOKE`):** Runs on scoped App PRs with `<= 3` Acceptance Criteria and no core schema/entrypoint modifications.
- **Full Regression (`FULL_REGRESSION`):** Triggered automatically on `push`/`merge`/`release` events, database schema/migration changes, shared `lib/` updates, or `> 3` Acceptance Criteria.

## 3. Run History & Coverage Log
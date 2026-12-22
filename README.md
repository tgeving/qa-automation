# QA Automation — Multi-Project Multi-Agent Orchestrator

An AI-driven, stateful multi-agent QA orchestration and test automation platform supporting multiple full-stack applications (`jobtracker` and `holiday_inventory` — FastAPI + PostgreSQL backends & React + Vite + TypeScript UIs).

## Two-Track Architecture: App PR vs. AI-Generated QA PR

To keep application changes clearly separated from automated test authoring, the pipeline distinguishes between the **App PR** (input) and the **AI-Generated QA PR** (output):

| Concept | What It Is | Repository | Naming & Fields |
| :--- | :--- | :--- | :--- |
| **App PR** *(Input)* | Feature or bugfix PR opened/merged in an application repository that triggers QA triage and regression checks. | `tgeving/jobtracker-backend`<br/>`tgeving/jobtracker-frontend`<br/>`tgeving/holiday_inventory` | `app_repo`, `app_pr_number`<br/>CLI: `--app-pr <N>` (`--pr <N>` alias) |
| **AI-Generated QA PR** *(Output)* | Automated test-authoring PR opened by the QA Agent pipeline for human review before merging into `main`. | `tgeving/qa-automation` | • **Branch:** `ai-qa/<project>/app-pr-<N>`<br/>• **PR Title:** `[AI-Generated QA][<project>] Tests for <app_repo> App PR #<N>`<br/>• **Labels:** `ai-generated-qa`, `needs-human-review` |

## Complete Multi-Agent Architecture & Data Flow

```mermaid
flowchart TD
    START([START]) --> PRD[0. Upstream: PRD / Spec + KBAs -> prd_agent.py -> prd_gap_report.md]
    PRD --> ENTRY{PR / Diff or Codebase Audit?}

    ENTRY -->|PR / Diff| CI[1. CI Regression Check on qa-automation@main]
    CI --> MDEV[master_dev_agent.py + project_context.py]
    MDEV --> BEDEV[be_dev_agent.py: API/DB diffs & inventory]
    MDEV --> FEDEV[fe_dev_agent.py: UI diffs & inventory]
    BEDEV --> HAND[dev_handoff.json + dev_handoff_summary.md]
    FEDEV --> HAND
    HAND --> QAA[2. qa_architect.py -> CONVENTIONS.md + suite_inventory.json + placement_plan.json]
    QAA --> QAR[qa_agent.py -> BE / FE / Manual Sub-Agents + TEST_PLAN.md + qa_triage_report.json]
    QAR --> QAPR[AI QA PR: ai-qa/project/app-pr-N]

    ENTRY -->|Codebase Audit| AUDIT{BE or FE?}
    AUDIT -->|BE| BEQA[be_qa_agent.py + be_qa_agent.md]
    AUDIT -->|FE| FEQA[fe_qa_agent.py + fe_qa_agent.md]
    BEQA --> LLM_CTX[Gemini LLM: Consult qa_architect.py conventions & suite inventory]
    FEQA --> LLM_CTX
    LLM_CTX --> LLM_GEN[Gemini LLM: Coverage Matrix .md + Missing Test Specs]
    LLM_GEN --> ARCH[Optional 2nd-Pass QA Architect Review & AST Normalization]
    ARCH --> BACK[Apply Tests & Libs: api/*.py, api/lib/*.py, conftest.py & e2e/*.spec.ts]
    BACK --> QAPR

    QAPR --> MERGE[Human Review & Merge to main]
    MERGE --> GATE[3. qa_master.py -> Convention Gate]
    GATE --> TESTS[pytest tests/api + playwright tests/e2e]
    TESTS --> RES{All Pass?}
    RES -->|Drift| HEAL[Self-Heal & Rerun]
    HEAL --> TESTS
    RES -->|Defect| NOT[RELEASE_BLOCKED -> notifier.py]
    NOT --> TRK[issue_tracker.py -> qa_master_report.json]
    RES -->|Pass| TRK
    TRK --> STOP([END])
````
    
## Requirements & Prerequisites

* **Python:** `3.10+` (`3.11+` recommended) with `pip`
* **Node.js & npm:** `Node.js v18+ LTS` and `npm` (required for Playwright E2E test execution)
* **Git:** Required on `PATH` for diff inspection, branch creation (`ai-qa/<project>/app-pr-<N>`), commits, and pushes
* **Optional PR/MR CLI:** [GitHub CLI](https://cli.github.com/) (`gh auth login`) or `glab` for automated PR/MR creation
* **Python Packages (`requirements.txt`):** `pytest`, `requests`, `jsonschema`
* **Node Packages (`package.json`):** `@playwright/test` and Chromium browser binaries
* **Optional Local Sibling Repositories (for local diff inspection):**
  * `../jobtracker-backend`
  * `../jobtracker-frontend` (`../jobtracker_fe`)
  * `../holiday_inventory`

## Installation

```bash
# 1. Clone the repository
git clone [https://github.com/tgeving/qa-automation.git](https://github.com/tgeving/qa-automation.git)
cd qa-automation

# 2. (Recommended) Create and activate a Python virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. Install Node dependencies and Playwright Chromium browser
npm install
npx playwright install chromium
```

## Configuration

### 1. Environment Variables
Set the following environment variables locally (in your shell or CI secrets) depending on which agents and integrations you run:

| Variable | Required? | Default | Purpose |
| :--- | :--- | :--- | :--- |
| `GEMINI_API_KEY` | Required for LLM audit/apply runs | None | Authenticates Gemini generateContent calls in be_dev_agent.py, fe_dev_agent.py, fe_qa_agent.py, and be_qa_agent.py (including optional LLM syntax fallback repair). |
| `GEMINI_MODEL` | Optional |	gemini-2.5-flash | Gemini model ID used for codebase audits, QA Architect review passes, and test generation. |
| `JOBTRACKER_API_URL` |Optional (for JobTracker API clients)	| `http://localhost:8000`	Base URL used by generated/scaffolded API library clients (e.g., `tests/jobtracker/api/lib/*.py`) and `ensure_conftest_hierarchy`. |
| `GITHUB_TOKEN` | Required for `--open-pr`, failure Defect Issues, & PR alerts | None | Authenticates GitHub REST API calls to fetch App PR diffs, open **AI-Generated QA PRs**, open **Release-Blocked Defect Issues**, and comment on failing **App PRs**. |
| `GITLAB_TOKEN` | Optional (GitLab MR fallback) | None | Authenticates GitLab REST API merge request creation when `glab` CLI is unavailable (`CI_JOB_TOKEN` also supported). |
| `PYTHONUNBUFFERED` | Recommended for CLI runs | None | Set to `1` (or use `python -u`) so live agent status and Playwright lines stream immediately in PowerShell. |
| `ALERT_WEBHOOK_URL` | Optional (for Slack/Discord/Teams alerts) | None | Incoming webhook URL notified immediately whenever API or E2E suites fail. |
| `QA_AUTOMATION_REPO` | Optional | `tgeving/qa-automation` | Target repository where `qa_agent.py` opens AI-Generated QA PRs. |
| `API_BASE_URL` | Optional (for API tests) | `http://localhost:8000` | Base URL used by Pytest API suites and BE Dev Agent OpenAPI schema inspection. |
| `UI_BASE_URL` | Optional (for E2E tests) | `http://localhost:5173` | Base URL used by Playwright E2E specs (`playwright.config.ts`). |
| `JIRA_BASE_URL` | Optional (for Jira sync) | None | Jira Cloud/Server base URL (e.g., `https://yourorg.atlassian.net`). |
| `JIRA_USER_EMAIL` | Optional (for Jira sync) | None | Email/username for Jira REST API authentication. |
| `JIRA_API_TOKEN` | Optional (for Jira sync) | None | API token for Jira REST API authentication. |
| `JIRA_DEFAULT_ISSUE` | Optional (for Jira sync) | None | Fallback Jira issue key when `--jira-issue` is not passed on the CLI. |

**Example (Windows PowerShell):**
```powershell
$env:PYTHONUNBUFFERED = "1"
$env:GEMINI_API_KEY = "AIza_your_key_here"
$env:GITHUB_TOKEN = "ghp_your_token_here"
$env:ALERT_WEBHOOK_URL = "[https://hooks.slack.com/services/]", "[https://hooks.slack.com/services/]..."
$env:API_BASE_URL = "http://localhost:8000"
$env:JOBTRACKER_API_URL = "http://localhost:8000"
$env:UI_BASE_URL = "http://localhost:5173"
```

### 2. Project Context & Routing (`agents/project_context.py`)
Each supported application has a canonical project key, repository mapping, domain markdown file, and scoped test directories:

| Project Key | App Repositories | Domain Context | Test & Helper Directories |
| :--- | :--- | :--- | :--- |
| **`jobtracker`** | `tgeving/jobtracker-backend`<br/>`tgeving/jobtracker-frontend` | `agents/projects/jobtracker.md` | `tests/jobtracker/api/`<br/>`tests/jobtracker/api/lib/`<br/>`tests/jobtracker/e2e/`<br/>`tests/jobtracker/lib/` |
| **`holiday_inventory`** | `tgeving/holiday_inventory` | `agents/projects/holiday_inventory.md` | `tests/holiday_inventory/api/`<br/>`tests/holiday_inventory/e2e/`<br/>`tests/holiday_inventory/lib/` |

**To onboard a new project:**
1. Add the repository-to-project mapping in `agents/project_context.py`.
2. Create `agents/projects/<new_project>.md` documenting API endpoints, database schema rules, and UI locator conventions.
3. Create `tests/<new_project>/api/`, `tests/<new_project>/e2e/`, and `tests/<new_project>/lib/`.

## Agent Roles & Responsibilities

| Agent | Module | Role & Output |
| :--- | :--- | :--- |
| **Project Context** | `agents/project_context.py` | Resolves canonical project keys (`jobtracker`, `holiday_inventory`) from `--project` or `--repo` and loads project domain context (`m:m` repo-to-project knowledge). |
| **PRD Agent** | `agents/prd_agent.py` | Audits upstream PRDs against `agents/templates/prd_template.md` and `agents/knowledge_base/*.md` (checking ACs, MVP, DB migrations, legacy compatibility, permissions, and feature flags) and outputs `artifacts/prd_gap_report.md`. |
| **Master Dev Agent** | `agents/master_dev_agent.py` | Inspects App PRs or local commits, dispatches diffs to BE/FE Dev Agents, and emits `artifacts/<project>/dev_handoff.json`. |
| **BE Dev Agent** | `agents/be_dev_agent.py` |	Collects repo snapshots, extracts FastAPI routes, reads git history (get_endpoint_inventory), runs Gemini QA harness audits, and supports `--apply` / `--apply-dry-run` with `py_compile` rollback.
| **FE Dev Agent** | `agents/fe_dev_agent.py` |	Collects FE snapshots, git history, components, and data-testids (get_ui_inventory), runs Gemini UI audits, and supports `--apply` / `--apply-dry-run` for Playwright specs with optional tsc `--noEmit` rollback.
| **FE QA Agent** | `agents/fe_qa_agent.py` | Consumes `fe_dev_agent.get_ui_inventory` and FE snapshots, streams timestamped live logs, runs a bounded 3-attempt self-healing loop (`--max-attempts 3`, `--force-heal`) with Playwright `error-context.md`, restores original POM/spec files and blocks PR/MR on failure, stages only the POM and spec files (skipping `git commit` if unchanged), and opens PRs/MRs via `gh` / `glab` (with REST API fallback) plus a clickable `[MR/PR]` terminal link. |
| **BE QA Agent** |	`agents/be_qa_agent.py` |	Consumes be_dev_agent.get_endpoint_inventory (with git fallback), runs an optional 2nd-pass QA Architect review, ensures conftest.py hierarchy, scaffolds/updates OOP API libraries (api/lib/*.py), normalizes/deduplicates Pytest suites with AST/syntax auto-repair, and rolls back on py_compile failure.
| **QA Architect Agent** | `agents/qa_architect.py` | **Suite Knowledge Holder:** AST-indexes `tests/<project>/api/`, `e2e/`, and `lib/`, enforces `agents/CONVENTIONS.md`, and emits `suite_placement_plan.json` (`update_existing_test`, `append_to_existing_file`, or `create_new_file`). |
| **QA Agent & Subagents** | `agents/qa_agent.py`<br/>`agents/subagents/*` | Selects `TARGETED_PR_SMOKE` vs. `FULL_REGRESSION`, dispatches ACs to BE/FE/Manual subagents, updates `artifacts/<project>/TEST_PLAN.md` (from `test_plan_template.md`), and opens an **AI-Generated QA PR** (`ai-qa/<project>/app-pr-<N>`). |
| **Failure Notifier** | `agents/notifier.py` | On API or E2E failure, opens a `release-blocked` Defect Issue in the App Repo, comments on the triggering App PR, sends a Slack/Discord webhook alert, and logs to `artifacts/<project>/alerts.json`. |
| **Issue Tracker Sync** | `agents/issue_tracker.py` | Logs all orchestration events, defect URLs, and QA PR links to Jira (when configured) and `artifacts/<project>/tracking_tickets.json`. |
| **QA Master** | `agents/qa_master.py` | Top-level orchestrator enforcing `CONVENTIONS.md`, running project-scoped regression suites, triggering closed-loop self-healing + suite reruns on test drift, escalating failures via `notifier.py`, and syncing tracking records. |

## Usage Examples

### 1. Audit an Upstream PRD (`PRD Agent`)
```bash
python agents/prd_agent.py --prd agents/templates/prd_template.md
```

### 2. Run Codebase Audits & Apply Generated Tests (`be_dev_agent`, `fe_dev_agent`, `fe_qa_agent`, `be_qa_agent`)
```bash
# Preview prompts without calling Gemini
python agents/be_dev_agent.py --dry-run
python agents/fe_dev_agent.py --fe-repo ../jobtracker-frontend --dry-run
python agents/fe_qa_agent.py --fe-repo ../jobtracker-frontend --dry-run
python agents/be_qa_agent.py --be-repo ../jobtracker-backend --dry-run

# FE QA self-healing loop with live logs, rollback guardrails, and automatic PR creation
$env:PYTHONUNBUFFERED = "1"
python -u agents/fe_qa_agent.py `
  --fe-repo ..\jobtracker_fe `
  --pom-file tests\jobtracker\pom\JobsPage.ts `
  --spec-file tests\jobtracker\e2e\jobs.spec.ts `
  --out artifacts\jobtracker\pom_diagnosis.md `
  --apply `
  --max-attempts 3 `
  --workers 1 `
  --open-mr `
  --mr-tool gh

# BE QA audit + QA Architect review + library/conftest/test apply
python agents/be_qa_agent.py --be-repo ../jobtracker-backend --be-branch master --out artifacts/jobtracker/be_qa_audit.md --apply-dry-run
python agents/be_qa_agent.py --be-repo ../jobtracker-backend --be-branch master --out artifacts/jobtracker/be_qa_audit.md --apply

# Reuse an existing BE QA markdown audit without re-calling Gemini
python agents/be_qa_agent.py --skip-llm --out artifacts/jobtracker/be_qa_audit.md --no-architect-review --apply-dry-run
```

### 3. Run the QA Architect Standalone (Inspect Suite Inventory & Placement Plan)
```bash
python agents/qa_architect.py --project jobtracker
python agents/qa_architect.py --project holiday_inventory
```

### 4. Run the Full End-to-End Pipeline (QA Master)
```bash
# Local sibling repo diff mode + run regression suites + update TEST_PLAN.md
python agents/qa_master.py --project jobtracker --run-tests

# Triage a specific App PR in jobtracker-backend and log to Jira
python agents/qa_master.py --repo tgeving/jobtracker-backend --app-pr 12 --jira-issue JT-42 --run-tests

# Full CI automation mode: triage App PR, validate conventions, run tests, notify on failure, and open an AI-Generated QA PR
python agents/qa_master.py --repo tgeving/holiday_inventory --project holiday_inventory --app-pr 4 --run-tests --open-pr
```

### 5. Run Project-Scoped Test Suites Directly
```bash
# JobTracker suites
pytest tests/jobtracker/api -v
npx playwright test tests/jobtracker/e2e --project=chromium

# Holiday Inventory suites
pytest tests/holiday_inventory/api -v
npx playwright test tests/holiday_inventory/e2e --project=chromium
```

## Artifact & Git Hygiene

Generated outputs (`artifacts/`, `agents/out/`, `test-results/`, `playwright-report/`) are ignored in `.gitignore` and excluded from `fe_qa_agent.py` commits. If any were previously tracked on a branch:

```powershell
git rm -r --cached artifacts agents/out --ignore-unmatch
```

## Directory Structure

```text
qa-automation/
├── .github/workflows/
│   └── qa-suite.yml                        # CI validation, orchestration, and artifact upload
├── agents/
│   ├── CONVENTIONS.md                      # Cross-repo locator, API, and AI-Generated QA PR conventions
│   ├── issue_tracker.py                    # Jira REST API & local tracking_tickets.json audit logger
│   ├── notifier.py                         # GitHub Defect Issue, App PR comment, Webhook & alerts.json escalator
│   ├── project_context.py                  # Project resolver & markdown context loader
│   ├── prd_agent.py                        # Upstream PRD & KBA requirements auditor
│   ├── master_dev_agent.py                 # App PR tracker & Ready-for-Testing formatter
│   ├── be_dev_agent.py                     # Repo snapshots, route inventory, audit & Pytest test applier
│   ├── fe_dev_agent.py                     # UI inventory, audit & Playwright spec applier
│   ├── fe_qa_agent.py                      # FE inventory-diffed QA auditor, 3-attempt healer & PR/MR opener
│   ├── be_qa_agent.py                      # BE inventory-diffed QA auditor, Architect reviewer & AST applier
│   ├── qa_architect.py                     # Suite AST indexer, conventions holder & placement router
│   ├── qa_agent.py                         # Placement executor, TEST_PLAN.md updater & AI-Generated QA PR creator
│   ├── qa_master.py                        # Top-level orchestrator, convention gate, self-heal rerun & notifier
│   ├── knowledge_base/
│   │   └── README.md                       # Domain Knowledge Base Articles (KBAs) consulted by PRD Agent
│   ├── projects/
│   │   ├── jobtracker.md                   # JobFinder Application Tracker domain context
│   │   └── holiday_inventory.md            # Holiday Village Inventory domain context
│   ├── prompts/
│   │   ├── be_dev_agent.md                 # Project-agnostic BE Dev Agent prompt
│   │   └── fe_dev_agent.md                 # Project-agnostic FE Dev Agent prompt
│   ├── schemas/
│   │   ├── acceptance_criteria.schema.json # Dev -> QA Acceptance Criteria contract
│   │   └── suite_placement_plan.schema.json# QA Architect -> QA Agent placement contract
│   ├── subagents/
│   │   ├── be_test_subagent.py             # Pytest API test updater/appender/generator
│   │   ├── fe_test_subagent.py             # Playwright E2E test updater/appender/generator
│   │   └── manual_test_subagent.py         # Manual/exploratory test plan generator
│   └── templates/
│       ├── prd_template.md                 # Baseline PRD template
│       └── test_plan_template.md           # Baseline Master Test Plan template
├── tests/
│   ├── jobtracker/
│   │   ├── api/                            # Pytest suites for jobtracker-backend
│   │   │   └── lib/                        # OOP API clients for jobtracker-backend
│   │   ├── e2e/                            # Playwright specs for jobtracker-frontend
│   │   └── lib/                            # Shared fixtures & helpers for jobtracker
│   └── holiday_inventory/
│       ├── api/                            # Pytest suites for holiday_inventory backend
│       ├── e2e/                            # Playwright specs for holiday_inventory UI
│       └── lib/                            # Shared fixtures & helpers for holiday_inventory
└── artifacts/                              # Project-scoped handoffs, inventories, TEST_PLAN.md, alerts & tracking logs
```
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
flowchart TB
    subgraph Upstream ["0. Upstream Requirements"]
        PRD["Feature PRD / Spec"] --> PRDAgent["PRD Agent<br/>agents/prd_agent.py"]
        PRDAgent --> PRDReport["artifacts/prd_gap_report.md<br/>(Validates against prd_template.md)"]
    end

    subgraph AppRepo ["1. App Repo (jobtracker / holiday_inventory)"]
        AppPR["App PR #N or Local Diff"] --> ExistingCI["CI Regression Check<br/>Runs existing tests on qa-automation@main"]
        AppPR --> MasterDev["Master Dev Agent<br/>agents/master_dev_agent.py<br/>+ project_context.py"]
        MasterDev --> BEDev["BE Dev Agent<br/>agents/be_dev_agent.py<br/>(FastAPI /openapi.json + DB/API diffs)"]
        MasterDev --> FEDev["FE Dev Agent<br/>agents/fe_dev_agent.py<br/>(React / Vite / TS UI diffs)"]
        BEDev --> DevHandoff["Dev Handoff Contract<br/>artifacts/&lt;project&gt;/dev_handoff.json<br/>+ dev_handoff_summary.md"]
        FEDev --> DevHandoff
    end

    subgraph QARepo ["2. QA Repo (tgeving/qa-automation)"]
        DevHandoff --> QAArch["QA Architect Agent<br/>agents/qa_architect.py<br/>(AST-indexes api/, e2e/, lib/ &amp; CONVENTIONS.md)"]
        QAArch --> Inventory["artifacts/&lt;project&gt;/suite_inventory.json"]
        QAArch --> PlacementPlan["Suite Placement Plan<br/>artifacts/&lt;project&gt;/suite_placement_plan.json<br/>(update_existing | append | create_new_file)"]

        PlacementPlan --> QAAgent["QA Agent<br/>agents/qa_agent.py"]
        QAAgent --> BESub["BE Test Sub-Agent<br/>tests/&lt;project&gt;/api/*.py"]
        QAAgent --> FESub["FE Test Sub-Agent<br/>tests/&lt;project&gt;/e2e/*.spec.ts"]
        QAAgent --> ManualSub["Manual Test Sub-Agent<br/>Exploratory / Non-Automatable Checklist"]

        BESub --> AIQAPR["AI-Generated QA PR<br/>branch: ai-qa/&lt;project&gt;/app-pr-N<br/>title: [AI-Generated QA][&lt;project&gt;] ...<br/>labels: ai-generated-qa, needs-human-review"]
        FESub --> AIQAPR
        ManualSub --> TriageReport["artifacts/&lt;project&gt;/qa_triage_report.json"]

        AIQAPR --> HumanMerge["Human Review &amp; Merge to main"]
    end

    subgraph Orchestration ["3. QA Master Execution & Failure Triage (agents/qa_master.py)"]
        QAMaster["QA Master Orchestrator"] --> RunPytest["pytest tests/&lt;project&gt;/api -v"]
        QAMaster --> RunPW["npx playwright test tests/&lt;project&gt;/e2e"]
        RunPytest --> Classify{"Failure Classification"}
        RunPW --> Classify
        Classify -->|All Pass| Passed["PASSED"]
        Classify -->|Locator / Selector / Schema Drift| Drift["TEST_DRIFT_SELF_HEAL_CANDIDATE"]
        Classify -->|App Regression / 500 Error| Defect["APP_DEFECT_RELEASE_BLOCKED"]
        Classify --> MasterReport["artifacts/&lt;project&gt;/qa_master_report.json"]
    end

    PRDReport -.-> AppPR
    HumanMerge -.-> ExistingCI
    QAAgent --> QAMaster
```

## Requirements & Prerequisites

* **Python:** `3.10+` (`3.11+` recommended) with `pip`
* **Node.js & npm:** `Node.js v18+ LTS` and `npm` (required for Playwright E2E test execution)
* **Git:** Required on `PATH` for diff inspection, branch creation (`ai-qa/<project>/app-pr-<N>`), commits, and pushes
* **Python Packages (`requirements.txt`):** `pytest`, `requests`, `jsonschema`
* **Node Packages (`package.json`):** `@playwright/test` and Chromium browser binaries
* **Optional Local Sibling Repositories (for local diff inspection):**
  * `../jobtracker-backend`
  * `../jobtracker-frontend`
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
Set the following environment variables locally (in your shell or CI secrets) depending on which agents and test suites you run:

| Variable | Required? | Default | Purpose |
| :--- | :--- | :--- | :--- |
| `GITHUB_TOKEN` | Required for `--open-pr` & private repo API calls | None | Authenticates GitHub REST API calls to fetch App PR diffs and open/label **AI-Generated QA PRs**. |
| `QA_AUTOMATION_REPO` | Optional | `tgeving/qa-automation` | Target repository where `qa_agent.py` opens AI-Generated QA PRs. |
| `API_BASE_URL` | Optional (for API tests) | `http://localhost:8000` | Base URL used by Pytest API suites and BE Dev Agent OpenAPI schema inspection. |
| `UI_BASE_URL` | Optional (for E2E tests) | `http://localhost:5173` | Base URL used by Playwright E2E specs (`playwright.config.ts`). |

**Example (Windows PowerShell):**
```powershell
$env:GITHUB_TOKEN = "ghp_your_token_here"
$env:API_BASE_URL = "http://localhost:8000"
$env:UI_BASE_URL = "http://localhost:5173"
```

### 2. Project Context & Routing (`agents/project_context.py`)
Each supported application has a canonical project key, repository mapping, domain markdown file, and scoped test directories:

| Project Key | App Repositories | Domain Context | Test & Helper Directories |
| :--- | :--- | :--- | :--- |
| **`jobtracker`** | `tgeving/jobtracker-backend`<br/>`tgeving/jobtracker-frontend` | `agents/projects/jobtracker.md` | `tests/jobtracker/api/`<br/>`tests/jobtracker/e2e/`<br/>`tests/jobtracker/lib/` |
| **`holiday_inventory`** | `tgeving/holiday_inventory` | `agents/projects/holiday_inventory.md` | `tests/holiday_inventory/api/`<br/>`tests/holiday_inventory/e2e/`<br/>`tests/holiday_inventory/lib/` |

**To onboard a new project:**
1. Add the repository-to-project mapping in `agents/project_context.py`.
2. Create `agents/projects/<new_project>.md` documenting API endpoints, database schema rules, and UI locator conventions.
3. Create `tests/<new_project>/api/`, `tests/<new_project>/e2e/`, and `tests/<new_project>/lib/`.

## Agent Roles & Responsibilities

| Agent | Module | Role & Output |
| :--- | :--- | :--- |
| **Project Context** | `agents/project_context.py` | Resolves canonical project keys (`jobtracker`, `holiday_inventory`) from `--project` or `--repo` and loads project domain context. |
| **PRD Agent** | `agents/prd_agent.py` | Validates upstream feature PRDs against `agents/templates/prd_template.md` and outputs `artifacts/prd_gap_report.md`. |
| **Master Dev Agent** | `agents/master_dev_agent.py` | Inspects App PRs or local commits, dispatches diffs to BE/FE Dev Agents, and emits `artifacts/<project>/dev_handoff.json`. |
| **BE & FE Dev Agents** | `agents/be_dev_agent.py`<br/>`agents/fe_dev_agent.py` | Analyze FastAPI `/openapi.json` + backend diffs and React/TypeScript diffs to emit JSON Acceptance Criteria. |
| **QA Architect Agent** | `agents/qa_architect.py` | **Suite Knowledge Holder:** AST-indexes `tests/<project>/api/`, `e2e/`, and `lib/`, enforces `agents/CONVENTIONS.md`, and emits `suite_placement_plan.json` (`update_existing_test`, `append_to_existing_file`, or `create_new_file`). |
| **QA Agent & Subagents** | `agents/qa_agent.py`<br/>`agents/subagents/*` | Dispatches backend, frontend, and manual ACs to `be_test_subagent.py`, `fe_test_subagent.py`, and `manual_test_subagent.py`, then opens an **AI-Generated QA PR** (`ai-qa/<project>/app-pr-<N>`). |
| **QA Master** | `agents/qa_master.py` | End-to-end orchestrator executing the pipeline, running project-scoped regression suites, and classifying failures (`PASSED`, `TEST_DRIFT_SELF_HEAL_CANDIDATE`, or `APP_DEFECT_RELEASE_BLOCKED`). |

## Usage Examples

### 1. Validate an Upstream PRD (`PRD Agent`)
```bash
python agents/prd_agent.py --prd path/to/feature_prd.md
```

### 2. Run the QA Architect Standalone (Inspect Suite Inventory & Placement Plan)
```bash
python agents/qa_architect.py --project jobtracker
python agents/qa_architect.py --project holiday_inventory
```
*Outputs:* `artifacts/<project>/suite_inventory.json` and `artifacts/<project>/suite_placement_plan.json`.

### 3. Run the Full End-to-End Pipeline (`QA Master`)
```bash
# Local sibling repo diff mode + run regression suites
python agents/qa_master.py --project jobtracker --run-tests

# Triage a specific App PR in jobtracker-backend and run regression suites
python agents/qa_master.py --repo tgeving/jobtracker-backend --app-pr 12 --run-tests

# Full CI automation mode: triage App PR, run tests, and open an AI-Generated QA PR
python agents/qa_master.py --repo tgeving/holiday_inventory --project holiday_inventory --app-pr 4 --run-tests --open-pr
```

### 4. Run Project-Scoped Test Suites Directly
```bash
# JobTracker suites
pytest tests/jobtracker/api -v
npx playwright test tests/jobtracker/e2e --project=chromium

# Holiday Inventory suites
pytest tests/holiday_inventory/api -v
npx playwright test tests/holiday_inventory/e2e --project=chromium
```

## Directory Structure

```text
qa-automation/
├── .github/workflows/
│   └── qa-suite.yml                        # CI validation, orchestration, and artifact upload
├── agents/
│   ├── CONVENTIONS.md                      # Cross-repo locator, API, and AI-Generated QA PR conventions
│   ├── project_context.py                  # Project resolver & markdown context loader
│   ├── prd_agent.py                        # Upstream PRD requirements & schema validator
│   ├── master_dev_agent.py                 # App PR tracker & Ready-for-Testing formatter
│   ├── be_dev_agent.py                     # FastAPI/PostgreSQL domain diff analyzer
│   ├── fe_dev_agent.py                     # React/Vite/TypeScript domain diff analyzer
│   ├── qa_architect.py                     # Suite AST indexer, conventions holder & placement router
│   ├── qa_agent.py                         # Placement executor & AI-Generated QA PR creator
│   ├── qa_master.py                        # Top-level orchestrator & failure classifier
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
│       └── prd_template.md                 # Baseline PRD template
├── tests/
│   ├── jobtracker/
│   │   ├── api/                            # Pytest suites for jobtracker-backend
│   │   ├── e2e/                            # Playwright specs for jobtracker-frontend
│   │   └── lib/                            # Shared fixtures & helpers for jobtracker
│   └── holiday_inventory/
│       ├── api/                            # Pytest suites for holiday_inventory backend
│       ├── e2e/                            # Playwright specs for holiday_inventory UI
│       └── lib/                            # Shared fixtures & helpers for holiday_inventory
└── artifacts/                              # Project-scoped handoff JSONs, inventories & placement plans
```
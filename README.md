# QA Automation — Multi-Project Multi-Agent Orchestrator

An AI-driven, stateful multi-agent QA orchestration and test automation platform supporting multiple full-stack applications (`jobtracker` and `holiday_inventory` — FastAPI + PostgreSQL backends & React + Vite + TypeScript UIs).

## Multi-Agent Architecture & Workflow Diagram

```mermaid
flowchart TD
    PRD[Feature PRD / Spec] --> PRDAgent[PRD Agent<br/>agents/prd_agent.py]
    PRDAgent --> Gate{PRD Approved?}
    Gate -- Missing Reqs --> Gap[Gap Analysis Report<br/>artifacts/prd_gap_report.md]
    Gate -- Approved --> Dev[Feature Development<br/>jobtracker / holiday_inventory]

    Dev -- PR Merged / Local Commit --> MasterDev[Master Dev Agent<br/>agents/master_dev_agent.py]
    MasterDev -- backend diff + openapi.json --> BEDev[BE Dev Agent<br/>agents/be_dev_agent.py]
    MasterDev -- UI diff + React components --> FEDev[FE Dev Agent<br/>agents/fe_dev_agent.py]

    BEDev -- JSON AC Contract --> Handoff[Dev Handoff & Ready for Testing<br/>artifacts/&lt;project&gt;/dev_handoff.json]
    FEDev -- JSON AC Contract --> Handoff

    Handoff --> QAAgent[QA Agent<br/>agents/qa_agent.py]
    QAAgent -- API / DB Layer --> BESub[BE Test Sub-Agent<br/>tests/&lt;project&gt;/api/*.py - Pytest]
    QAAgent -- UI / E2E Layer --> FESub[FE Test Sub-Agent<br/>tests/&lt;project&gt;/e2e/*.spec.ts - Playwright]
    QAAgent -- Exploratory / Visual --> ManSub[Manual Test Sub-Agent<br/>artifacts/&lt;project&gt;/manual_test_plan.md]

    BESub --> QAMaster[QA Master Orchestrator<br/>agents/qa_master.py]
    FESub --> QAMaster
    ManSub --> QAMaster

    QAMaster --> CI{Run Suites & Classify Failures}
    CI -- Test Drift / Selector Flake --> Heal[TEST_DRIFT_SELF_HEAL_CANDIDATE]
    CI -- App Defect --> Block[Release Blocked + Bug Triage]
    CI -- Passed --> Review[Human Review Gate<br/>PR Tagged for Review -> Merge to main]
```

## Supported Projects & Context Routing

Project context and test directories resolve automatically from `--project` or `--repo` via `agents/project_context.py`:

| Project Key | Repositories | Domain Context | Test Directories |
| :--- | :--- | :--- | :--- |
| **`jobtracker`** | `tgeving/jobtracker-backend`<br/>`tgeving/jobtracker-frontend` | `agents/projects/jobtracker.md` | `tests/jobtracker/api/`<br/>`tests/jobtracker/e2e/` |
| **`holiday_inventory`** | `tgeving/holiday_inventory` | `agents/projects/holiday_inventory.md` | `tests/holiday_inventory/api/`<br/>`tests/holiday_inventory/e2e/` |

## Agent Roles & Responsibilities

| Agent | Module | Role & Output |
| :--- | :--- | :--- |
| **Project Context** | `agents/project_context.py` | Resolves canonical project keys (`jobtracker`, `holiday_inventory`) from `--project` or `--repo` and loads project-specific domain markdown context. |
| **PRD Agent** | `agents/prd_agent.py` | Evaluates feature PRDs against `agents/templates/prd_template.md` for MVP scope, Acceptance Criteria, microservice dependencies, DB migrations, permissions, and feature flags. |
| **Master Dev Agent** | `agents/master_dev_agent.py` | Detects merged PRs on `main` (or local commits), dispatches domain diffs to BE/FE Dev Agents, links Jira ticket keys, and formats Ready for Testing sign-off notes. |
| **BE Dev Agent** | `agents/be_dev_agent.py` | Inspects backend diffs and live FastAPI `/openapi.json` schemas alongside project domain context to produce structured JSON Acceptance Criteria. |
| **FE Dev Agent** | `agents/fe_dev_agent.py` | Inspects frontend React/TypeScript diffs alongside project domain context to produce structured JSON Acceptance Criteria. |
| **QA Agent** | `agents/qa_agent.py` | Triages Acceptance Criteria into automated Pytest, automated Playwright, or manual test checklists; inspects project-scoped `tests/<project>/` suites; opens Human Review PRs. |
| **Test Sub-Agents** | `agents/subagents/*` | Generates project-scoped Pytest API specs (`be_test_subagent.py`), Playwright E2E specs (`fe_test_subagent.py`), and Markdown checklists (`manual_test_subagent.py`). |
| **QA Master** | `agents/qa_master.py` | End-to-end orchestrator running the full pipeline, executing project-scoped regression suites, and triaging failures into test drift vs. application defects. |

## How to Run (Prerequisites & Usage Examples)

### Prerequisites
- **Python 3.10+** (Python 3.11+ recommended) and **pip**
- **Git** (required on `PATH` for diff inspection, branch creation, commits, and pushes)
- **Node.js (v18+ LTS)** and **npm** (required for executing Playwright E2E tests)
- **Local repo clones** (`../jobtracker-backend`, `../jobtracker-frontend`, `../holiday_inventory`) for local diff mode, or network access to GitHub PRs

### Install Dependencies
```bash
# 1. Install Python test and HTTP dependencies
pip install -r requirements.txt

# 2. Install Playwright & Chromium for E2E test execution
npm install
npx playwright install chromium
```

### 1. Run the Full End-to-End Pipeline (`QA Master`)
```bash
# Run locally against uncommitted or latest commit changes (defaults to jobtracker)
python agents/qa_master.py

# Run against a specific GitHub PR in jobtracker-backend
python agents/qa_master.py --repo tgeving/jobtracker-backend --pr 1

# Run against holiday_inventory with regression test execution
python agents/qa_master.py --repo tgeving/holiday_inventory --project holiday_inventory --run-tests

# Full CI automation mode (triage PR, execute suites, and open a Human Review PR for generated tests)
$env:GITHUB_TOKEN="ghp_your_token_here"
python agents/qa_master.py --repo tgeving/jobtracker-backend --pr 1 --run-tests --open-pr
```

*Generated Outputs (scoped under `artifacts/<project>/` and `tests/<project>/`):*
- `artifacts/<project>/dev_handoff.json` — Combined Dev Agent context and impacted domains.
- `artifacts/<project>/ready_for_testing.md` — Formatted ticket comment with human-review sign-off notes.
- `tests/<project>/api/test_pr_<N>_api.py` — Generated Pytest API test scaffold.
- `tests/<project>/e2e/pr-<N>-e2e.spec.ts` — Generated Playwright E2E test scaffold.
- `artifacts/<project>/manual_test_plan_pr_<N>.md` — Exploratory and visual verification checklist.
- `artifacts/<project>/qa_master_report.json` — Final execution status and self-healing failure classification.

### 2. Run Upstream PRD Validation (`PRD Agent`)
```bash
python agents/prd_agent.py agents/templates/prd_template.md
```
*Generated Outputs:* `artifacts/prd_gap_report.md` and `artifacts/prd_gap_report.json`.

### 3. Run Individual Agents & Test Suites Step-by-Step
```bash
# Domain Dev Agents (BE & FE)
python agents/be_dev_agent.py --repo tgeving/jobtracker-backend --local-path ../jobtracker-backend
python agents/fe_dev_agent.py --repo tgeving/jobtracker-frontend --local-path ../jobtracker-frontend
python agents/be_dev_agent.py --repo tgeving/holiday_inventory --project holiday_inventory --subdir backend

# Master Dev Agent & QA Agent
python agents/master_dev_agent.py --repo tgeving/jobtracker-backend --latest-merged
python agents/qa_agent.py --project jobtracker

# Execute Project-Scoped Suites Directly
pytest tests/jobtracker/api -v
npx playwright test tests/jobtracker/e2e --project=chromium

pytest tests/holiday_inventory/api -v
npx playwright test tests/holiday_inventory/e2e --project=chromium
```

## Directory Structure

```text
qa-automation/
├── .github/workflows/
│   └── qa-suite.yml                        # CI validation, orchestration, and artifact upload
├── agents/
│   ├── CONVENTIONS.md                      # Cross-repo locator, API, and git conventions
│   ├── project_context.py                  # Project resolver & markdown context loader
│   ├── prd_agent.py                        # Upstream PRD requirements & schema validator
│   ├── master_dev_agent.py                 # Merged PR tracker & Ready-for-Testing formatter
│   ├── be_dev_agent.py                     # FastAPI/PostgreSQL domain diff analyzer
│   ├── fe_dev_agent.py                     # React/Vite/TypeScript domain diff analyzer
│   ├── qa_agent.py                         # AC triage, regression selector & PR creator
│   ├── qa_master.py                        # Top-level orchestrator & failure classifier
│   ├── projects/
│   │   ├── jobtracker.md                   # JobFinder Application Tracker domain context
│   │   └── holiday_inventory.md            # Holiday Village Inventory domain context
│   ├── prompts/
│   │   ├── be_dev_agent.md                 # Project-agnostic BE Dev Agent prompt
│   │   └── fe_dev_agent.md                 # Project-agnostic FE Dev Agent prompt
│   ├── schemas/
│   │   └── acceptance_criteria.schema.json # JSON contract between Dev & QA Agents
│   ├── subagents/
│   │   ├── be_test_subagent.py             # Pytest API test generator
│   │   ├── fe_test_subagent.py             # Playwright E2E test generator
│   │   └── manual_test_subagent.py         # Manual/exploratory test plan generator
│   └── templates/
│       └── prd_template.md                 # Baseline PRD template
├── tests/
│   ├── jobtracker/
│   │   ├── api/                            # Pytest suites for jobtracker-backend
│   │   └── e2e/                            # Playwright specs for jobtracker-frontend
│   └── holiday_inventory/
│       ├── api/                            # Pytest suites for holiday_inventory backend
│       └── e2e/                            # Playwright specs for holiday_inventory UI
└── artifacts/                              # Project-scoped handoff JSONs, gap reports & test plans
```
# jobtracker-qa-automation

An AI-driven, stateful multi-agent QA orchestration and test automation repository built for the **JobFinder Application Tracker** (`tgeving/jobTracker` — FastAPI + PostgreSQL backend & React + Vite + TypeScript UI).

---

## Multi-Agent Architecture & Workflow Diagram

```mermaid
flowchart TD
    PRD["Feature PRD / Spec"] --> PRDAgent["PRD Agent<br>agents/prd_agent.py"]
    PRDAgent -->|Gap Analysis Report| Gate1{"PRD Approved?"}
    Gate1 -->|Missing Reqs| PRD
    Gate1 -->|Approved| DevWork["Feature Development<br>tgeving/jobTracker: backend and UI"]

    DevWork -->|PR Merged to main| MasterDev["Master Dev Agent<br>agents/master_dev_agent.py"]
    MasterDev -->|backend diff + openapi.json| BEDev["BE Dev Agent<br>agents/be_dev_agent.py"]
    MasterDev -->|UI diff + React components| FEDev["FE Dev Agent<br>agents/fe_dev_agent.py"]

    BEDev -->|JSON AC Contract| Handoff["Dev Handoff & Ready for Testing<br>artifacts/dev_handoff.json"]
    FEDev -->|JSON AC Contract| Handoff

    Handoff --> QAAgent["QA Agent<br>agents/qa_agent.py"]
    QAAgent -->|API / DB Layer| BESub["BE Test Sub-Agent<br>tests/api/*.py - Pytest"]
    QAAgent -->|UI / E2E Layer| FESub["FE Test Sub-Agent<br>tests/e2e/*.spec.ts - Playwright"]
    QAAgent -->|Exploratory / Visual| ManSub["Manual Test Sub-Agent<br>artifacts/manual_test_plan.md"]

    BESub --> QAMaster["QA Master Orchestrator<br>agents/qa_master.py"]
    FESub --> QAMaster
    ManSub --> QAMaster

    QAMaster -->|Run Suites & Classify Failures| CI{"CI / Self-Healing Check"}
    CI -->|Test Drift / Selector Flake| QAAgent
    CI -->|App Defect| BugReport["Release Blocked + Bug Triage"]
    CI -->|Passed| HumanGate["Human Review Gate<br>PR Tagged for Review -> Merge to main"]
```

---

## Agent Roles & Responsibilities

| Agent | Module | Role & Output |
| :--- | :--- | :--- |
| **PRD Agent** | `agents/prd_agent.py` | Evaluates feature PRDs against `agents/templates/prd_template.md` for MVP scope, Acceptance Criteria, microservice dependencies, DB migrations, permissions, and feature flags. |
| **Master Dev Agent** | `agents/master_dev_agent.py` | Detects merged PRs on `main` (or local commits), dispatches domain diffs to BE/FE Dev Agents, links Jira ticket keys, and formats `Ready for Testing` sign-off notes. |
| **BE Dev Agent** | `agents/be_dev_agent.py` | Inspects `backend/` diffs and live FastAPI `/openapi.json` schemas to produce structured JSON Acceptance Criteria. |
| **FE Dev Agent** | `agents/fe_dev_agent.py` | Inspects `UI/` React/TypeScript diffs to produce structured JSON Acceptance Criteria for buckets, search, pagination, and modals. |
| **QA Agent** | `agents/qa_agent.py` | Triages Acceptance Criteria into automated Pytest, automated Playwright, or manual test checklists; inspects existing `tests/` for regression selection; opens Human Review PRs. |
| **Test Sub-Agents** | `agents/subagents/*` | Generates domain-compliant Pytest API specs (`be_test_subagent.py`), Playwright E2E specs (`fe_test_subagent.py`), and Markdown checklists (`manual_test_subagent.py`). |
| **QA Master** | `agents/qa_master.py` | End-to-end orchestrator running the full pipeline, executing regression suites, and triaging failures into test drift vs. application defects. |

---

## How to Run (Prerequisites & Usage Examples)

### Prerequisites
- **Python 3.10+** (Python 3.11+ recommended) and **pip**
- **Git** (required on `PATH` for diff inspection, branch creation, commits, and pushes)
- **Node.js (v18+ LTS)** and **npm** (required only if executing Playwright E2E tests in `tests/e2e/`)
- **Local `jobTracker` clone** (`../jobTracker`) for local diff mode, or network access to GitHub PRs (`tgeving/jobTracker`)

#### Install Dependencies
```powershell
# 1. Install Python test/HTTP dependencies (agent orchestration scripts use standard library only)
pip install -r requirements.txt

# 2. (Optional) Install Playwright & Chromium for E2E test execution
npm install
npx playwright install chromium
```

### 1. Run the Full End-to-End Pipeline (`QA Master`)
```powershell
# Run locally against uncommitted or latest commit changes in ../jobTracker
python agents/qa_master.py

# Run against a specific GitHub PR in tgeving/jobTracker
python agents/qa_master.py --repo tgeving/jobTracker --pr 1

# Run against a GitHub PR AND execute Pytest + Playwright regression suites
python agents/qa_master.py --repo tgeving/jobTracker --pr 1 --run-tests

# Full CI automation mode (triage PR, execute suites, and open a Human Review PR for generated tests)
$env:GITHUB_TOKEN="ghp_your_token_here"
python agents/qa_master.py --repo tgeving/jobTracker --pr 1 --run-tests --open-pr
```
**Generated Outputs:**
- `artifacts/dev_handoff.json` — Combined Dev Agent context and impacted domains.
- `artifacts/ready_for_testing.md` — Formatted ticket comment with human-review sign-off notes.
- `tests/api/test_pr_<N>_api.py` — Generated Pytest API test scaffold.
- `tests/e2e/pr-<N>-e2e.spec.ts` — Generated Playwright E2E test scaffold.
- `artifacts/manual_test_plan_pr_<N>.md` — Exploratory and visual verification checklist.
- `artifacts/qa_master_report.json` — Final execution status and self-healing failure classification.

### 2. Run Upstream PRD Validation (`PRD Agent`)
```powershell
# Validate the baseline template or pass the path to your feature PRD
python agents/prd_agent.py agents/templates/prd_template.md
```
**Generated Outputs:** `artifacts/prd_gap_report.md` and `artifacts/prd_gap_report.json`.

### 3. Run Individual Agents Step-by-Step
```powershell
# Domain Dev Agents (BE & FE)
python agents/be_dev_agent.py
python agents/fe_dev_agent.py
python agents/be_dev_agent.py --local-path "C:\Users\bug_c\Desktop\jobTracker"
python agents/fe_dev_agent.py --repo tgeving/jobTracker --pr 1

# Master Dev Agent (Merged PR Tracker & Handoff Formatter)
python agents/master_dev_agent.py
python agents/master_dev_agent.py --repo tgeving/jobTracker --latest-merged

# QA Agent (AC Triage & Test Generation)
python agents/qa_agent.py
$env:GITHUB_TOKEN="ghp_your_token_here"
python agents/qa_agent.py --open-pr
```

---

## Directory Structure

```text
jobtracker-qa-automation/
├── .github/workflows/
│   └── qa-suite.yml                        # CI validation, orchestration, and artifact upload
├── agents/
│   ├── CONVENTIONS.md                      # Cross-repo locator, API, and git conventions
│   ├── prd_agent.py                        # Upstream PRD requirements & schema validator
│   ├── master_dev_agent.py                 # Merged PR tracker & Ready-for-Testing formatter
│   ├── be_dev_agent.py                     # FastAPI/PostgreSQL domain diff analyzer
│   ├── fe_dev_agent.py                     # React/Vite/TypeScript domain diff analyzer
│   ├── qa_agent.py                         # AC triage, regression selector & PR creator
│   ├── qa_master.py                        # Top-level orchestrator & failure classifier
│   ├── schemas/
│   │   └── acceptance_criteria.schema.json # JSON contract between Dev & QA Agents
│   ├── subagents/
│   │   ├── be_test_subagent.py             # Pytest API test generator
│   │   ├── fe_test_subagent.py             # Playwright E2E test generator
│   │   └── manual_test_subagent.py         # Manual/exploratory test plan generator
│   └── templates/
│       └── prd_template.md                 # Baseline PRD template
├── tests/
│   ├── api/                                # Pytest suites validating FastAPI endpoints & DB state
│   └── e2e/                                # Playwright specs validating JobFinder UI workflows
└── artifacts/                              # Generated handoff JSONs, gap reports & test plans
```
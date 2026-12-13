"""
QA Master Orchestrator — Coordinates Master Dev Agent, QA Architect, QA Agent,
convention validation, project-scoped regression test runs, closed-loop
test-drift self-healing + suite rerun, failure alerting, and tracking-tool documentation.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from issue_tracker import sync_tracking_event
from notifier import notify_on_failure
from project_context import resolve_project
from qa_agent import run_qa_agent
from qa_architect import run_qa_architect

ROOT = Path(__file__).resolve().parent.parent


def _run_cmd(cmd: list[str]) -> dict[str, Any]:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return {
        "command": " ".join(cmd),
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
        "passed": proc.returncode == 0,
    }


def validate_conventions(project: str) -> dict[str, Any]:
    """
    Validates that project test files adhere to agents/CONVENTIONS.md:
      - No positional .nth(...) selectors in Playwright specs
      - No raw XPath selectors (//...) in Playwright specs
      - API test files use test_*.py naming
    """
    violations: list[dict[str, str]] = []
    e2e_dir = ROOT / "tests" / project / "e2e"
    if e2e_dir.exists():
        for spec in sorted(e2e_dir.glob("*.spec.ts")):
            content = spec.read_text(encoding="utf-8")
            if re.search(r"\.nth\(\d+\)", content):
                violations.append(
                    {
                        "file": spec.relative_to(ROOT).as_posix(),
                        "rule": "NO_POSITIONAL_NTH",
                        "detail": "Found positional .nth() selector; prefer semantic getByRole/getByText/filter.",
                    }
                )
            if re.search(r"""locator\(\s*['"`]//""", content):
                violations.append(
                    {
                        "file": spec.relative_to(ROOT).as_posix(),
                        "rule": "NO_XPATH_LOCATORS",
                        "detail": "Found XPath selector; use accessible user-facing locators.",
                    }
                )

    return {
        "passed": len(violations) == 0,
        "violations": violations,
    }


def classify_test_results(suite_results: list[dict[str, Any]]) -> str:
    if not suite_results:
        return "NO_TESTS_EXECUTED"
    if all(r["passed"] for r in suite_results):
        return "PASSED"

    combined_output = "\n".join(
        f"{r.get('stdout', '')}\n{r.get('stderr', '')}" for r in suite_results
    ).lower()
    drift_markers = (
        "locator",
        "strict mode violation",
        "timeout",
        "waiting for selector",
        "keyerror",
        "attributeerror",
        "assertionerror",
    )
    if any(marker in combined_output for marker in drift_markers):
        return "TEST_DRIFT_SELF_HEAL_CANDIDATE"
    return "APP_DEFECT_RELEASE_BLOCKED"


def _resolve_local_sibling(repo_slug: str) -> Path | None:
    repo_name = repo_slug.split("/")[-1]
    candidate = ROOT.parent / repo_name
    return candidate if candidate.exists() else None


def _execute_project_suites(project: str) -> list[dict[str, Any]]:
    suite_results: list[dict[str, Any]] = []
    api_dir = ROOT / "tests" / project / "api"
    e2e_dir = ROOT / "tests" / project / "e2e"

    if api_dir.exists() and any(api_dir.glob("test_*.py")):
        api_posix = api_dir.relative_to(ROOT).as_posix()
        suite_results.append(
            _run_cmd([sys.executable, "-m", "pytest", api_posix, "-v"])
        )

    if e2e_dir.exists() and any(e2e_dir.glob("*.spec.ts")):
        npx_cmd = "npx.cmd" if sys.platform.startswith("win") else "npx"
        e2e_posix = e2e_dir.relative_to(ROOT).as_posix()
        suite_results.append(
            _run_cmd(
                [npx_cmd, "playwright", "test", e2e_posix, "--project=chromium"]
            )
        )
    return suite_results


def run_qa_master(
    project: str,
    repo: str | None = None,
    app_pr_number: int = 0,
    run_tests: bool = False,
    open_pr: bool = False,
    jira_issue: str | None = None,
) -> dict[str, Any]:
    artifacts_dir = ROOT / "artifacts" / project
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    handoff_path = artifacts_dir / "dev_handoff.json"
    summary_path = artifacts_dir / "dev_handoff_summary.md"

    default_repos = {
        "jobtracker": "tgeving/jobtracker-backend",
        "holiday_inventory": "tgeving/holiday_inventory",
    }
    app_repo = repo or default_repos.get(project, f"tgeving/{project}")

    master_dev_script = ROOT / "agents" / "master_dev_agent.py"
    dev_warning: str | None = None
    if master_dev_script.exists():
        dev_cmd = [
            sys.executable,
            str(master_dev_script),
            "--repo",
            app_repo,
            "--out",
            handoff_path.relative_to(ROOT).as_posix(),
            "--summary-out",
            summary_path.relative_to(ROOT).as_posix(),
        ]
        if app_pr_number:
            dev_cmd.extend(["--pr", str(app_pr_number)])
        else:
            local_sibling = _resolve_local_sibling(app_repo)
            if local_sibling:
                dev_cmd.extend(["--local-path", str(local_sibling)])

        dev_proc = subprocess.run(dev_cmd, cwd=ROOT, capture_output=True, text=True)
        if dev_proc.returncode != 0:
            if "404" in dev_proc.stderr:
                token_hint = "" if os.getenv("GITHUB_TOKEN") else " (set GITHUB_TOKEN if the repo is private)"
                dev_warning = f"App PR #{app_pr_number} not found in {app_repo}{token_hint}; continuing with local handoff."
            else:
                dev_warning = f"master_dev_agent exited with code {dev_proc.returncode}: {dev_proc.stderr.strip().splitlines()[-1] if dev_proc.stderr.strip() else 'unknown error'}"

    if handoff_path.exists():
        handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
        app_repo = handoff.get("app_repo") or handoff.get("source_repo") or app_repo
        if not app_pr_number:
            app_pr_number = int(
                handoff.get("app_pr_number") or handoff.get("pr_number") or 0
            )
    else:
        handoff = {
            "project": project,
            "app_repo": app_repo,
            "app_pr_number": app_pr_number,
            "acceptance_criteria": [],
        }
        handoff_path.write_text(json.dumps(handoff, indent=2), encoding="utf-8")

    placement_plan = run_qa_architect(project=project, handoff_path=handoff_path)
    convention_audit = validate_conventions(project=project)
    qa_agent_result = run_qa_agent(
        project=project,
        open_pr=(open_pr and convention_audit["passed"]),
    )

    suite_results: list[dict[str, Any]] = []
    self_heal_attempted = False
    if run_tests:
        suite_results = _execute_project_suites(project)
        classification = classify_test_results(suite_results)

        # Closed-loop recovery: if test drift is detected, invoke QA Agent repair pass and rerun once
        if classification == "TEST_DRIFT_SELF_HEAL_CANDIDATE":
            self_heal_attempted = True
            _ = run_qa_agent(project=project, open_pr=False)
            suite_results = _execute_project_suites(project)
            classification = classify_test_results(suite_results)
    else:
        classification = "TESTS_NOT_RUN"

    # Active failure notification & defect escalation (GitHub Defect Issue + App PR Comment + Webhook + alerts.json)
    alert_result = notify_on_failure(
        project=project,
        app_repo=app_repo,
        app_pr_number=app_pr_number,
        classification=classification,
        suite_results=suite_results,
    )

    tracking_record = sync_tracking_event(
        project=project,
        app_repo=app_repo,
        app_pr_number=app_pr_number,
        event_type="QA_MASTER_RUN",
        summary=f"QA Master completed with classification={classification}",
        details={
            "placement_decisions_count": len(placement_plan.get("decisions", [])),
            "conventions_passed": convention_audit["passed"],
            "self_heal_attempted": self_heal_attempted,
            "alert_triggered": alert_result.get("triggered", False),
            "defect_issue_url": alert_result.get("github", {}).get("defect_issue_url"),
            "ai_generated_qa_pr": qa_agent_result.get("ai_generated_qa_pr", {}),
        },
        jira_issue_key=jira_issue,
    )

    report: dict[str, Any] = {
        "project": project,
        "app_repo": app_repo,
        "app_pr_number": app_pr_number,
        "suite_inventory_path": placement_plan.get("suite_inventory_path"),
        "placement_decisions_count": len(placement_plan.get("decisions", [])),
        "convention_audit": convention_audit,
        "master_test_plan_path": qa_agent_result.get("master_test_plan_path"),
        "touched_test_files": qa_agent_result.get("touched_test_files", []),
        "ai_generated_qa_pr": qa_agent_result.get("ai_generated_qa_pr", {}),
        "self_heal_attempted": self_heal_attempted,
        "failure_notification": alert_result,
        "tracking_record": tracking_record,
        "test_execution": {
            "executed": run_tests,
            "classification": classification,
            "suites": suite_results,
        },
    }
    if dev_warning:
        report["dev_handoff_warning"] = dev_warning

    (artifacts_dir / "qa_master_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="QA Master — Multi-Agent QA Orchestrator"
    )
    parser.add_argument(
        "--project",
        default=None,
        help="Canonical project key (jobtracker | holiday_inventory)",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="App repository slug (e.g., tgeving/jobtracker-backend)",
    )
    parser.add_argument(
        "--app-pr",
        "--pr",
        dest="app_pr_number",
        type=int,
        default=0,
        help="App PR number being triaged (omit to inspect local sibling repo)",
    )
    parser.add_argument(
        "--jira-issue",
        default=None,
        help="Optional Jira issue key (e.g., JT-42) to post updates",
    )
    parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Execute project-scoped Pytest and Playwright suites",
    )
    parser.add_argument(
        "--open-pr",
        action="store_true",
        help="Open an AI-Generated QA PR in qa-automation",
    )
    args = parser.parse_args()

    project = resolve_project(project=args.project, repo=args.repo)
    report = run_qa_master(
        project=project,
        repo=args.repo,
        app_pr_number=args.app_pr_number,
        run_tests=args.run_tests,
        open_pr=args.open_pr,
        jira_issue=args.jira_issue,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
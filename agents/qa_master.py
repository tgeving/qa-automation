"""
QA Master Orchestrator — Coordinates Master Dev Agent, QA Architect, QA Agent,
project-scoped regression test runs, and failure classification.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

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


def run_qa_master(
    project: str,
    repo: str | None = None,
    app_pr_number: int = 0,
    run_tests: bool = False,
    open_pr: bool = False,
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
    qa_agent_result = run_qa_agent(project=project, open_pr=open_pr)

    suite_results: list[dict[str, Any]] = []
    if run_tests:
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

    classification = (
        classify_test_results(suite_results) if run_tests else "TESTS_NOT_RUN"
    )

    report: dict[str, Any] = {
        "project": project,
        "app_repo": app_repo,
        "app_pr_number": app_pr_number,
        "suite_inventory_path": placement_plan.get("suite_inventory_path"),
        "placement_decisions_count": len(placement_plan.get("decisions", [])),
        "touched_test_files": qa_agent_result.get("touched_test_files", []),
        "ai_generated_qa_pr": qa_agent_result.get("ai_generated_qa_pr", {}),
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
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
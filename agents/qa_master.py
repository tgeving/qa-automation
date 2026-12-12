import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import shutil

from master_dev_agent import run_master_dev_agent
from qa_agent import triage_and_generate
from project_context import resolve_project, load_project_context


def run_test_suite(cmd: list[str], cwd: str = ".") -> dict:
    """Executes Pytest or Playwright and captures exit code + output."""
    resolved_cmd = list(cmd)
    if resolved_cmd:
        executable = shutil.which(resolved_cmd[0])
        if executable:
            resolved_cmd[0] = executable

    try:
        proc = subprocess.run(
            resolved_cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=120,
        )
        return {
            "command": " ".join(cmd),
            "returncode": proc.returncode,
            "passed": proc.returncode == 0,
            "stdout": proc.stdout[-4000:],
            "stderr": proc.stderr[-4000:],
        }
    except FileNotFoundError as exc:
        return {
            "command": " ".join(cmd),
            "returncode": 127,
            "passed": False,
            "stdout": "",
            "stderr": f"Runner not found in environment ({cwd}): {exc}",
        }


def classify_failure(output: str) -> str:
    """
    Distinguishes test drift / selector issues from genuine backend/frontend application regressions.
    """
    drift_markers = [
        "TimeoutError",
        "strict mode violation",
        "locator.waitFor",
        "waiting for locator",
        "Element is not attached",
    ]
    if any(marker in output for marker in drift_markers):
        return "TEST_DRIFT_SELF_HEAL_CANDIDATE"
    return "APPLICATION_DEFECT_BLOCK_RELEASE"


def execute_pipeline(
    repo_slug: str,
    local_path: str | None,
    pr_number: int | None,
    run_suites: bool,
    open_pr: bool,
    report_path: str,
    project_key: str = "jobtracker",
) -> dict:
    resolved_project = resolve_project(project=project_key, repo=repo_slug)
    _ = load_project_context(resolved_project)

    handoff_file = f"artifacts/{resolved_project}/dev_handoff.json"
    ready_md_file = f"artifacts/{resolved_project}/ready_for_testing.md"

    # Step 1: Master Dev Agent tracks PR/commit and builds Acceptance Criteria handoff
    handoff = run_master_dev_agent(
        repo_slug=repo_slug,
        local_path=local_path,
        pr_number=pr_number,
        out_json=handoff_file,
        out_md=ready_md_file,
    )

    # Step 2: QA Agent triages AC and generates/selects Pytest, Playwright, and Manual tests
    qa_summary = triage_and_generate(
        handoff_path=handoff_file,
        open_pr=open_pr,
        github_token=os.getenv("GITHUB_TOKEN"),
        project_key=resolved_project,
    )

    # Step 3: Execute project-scoped regression suites if requested
    execution_results = {}
    healing_actions = []

    project_api_dir = Path("tests") / resolved_project / "api"
    project_e2e_dir = Path("tests") / resolved_project / "e2e"

    if run_suites:
        if project_api_dir.exists() and any(project_api_dir.glob("test_*.py")):
            api_res = run_test_suite(["pytest", project_api_dir.as_posix(), "-v"])
            execution_results["pytest"] = api_res
            if not api_res["passed"]:
                classification = classify_failure(api_res["stdout"] + api_res["stderr"])
                healing_actions.append({"suite": "pytest", "classification": classification})

        if project_e2e_dir.exists() and any(project_e2e_dir.glob("*.spec.ts")):
            e2e_res = run_test_suite(["npx", "playwright", "test", project_e2e_dir.as_posix(), "--project=chromium"])
            execution_results["playwright"] = e2e_res
            if not e2e_res["passed"]:
                classification = classify_failure(e2e_res["stdout"] + e2e_res["stderr"])
                healing_actions.append({"suite": "playwright", "classification": classification})

    orchestration_report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "project": resolved_project,
        "source_repo": repo_slug,
        "pr_number": handoff.get("pr_number", 0),
        "domains_impacted": handoff.get("domains_impacted", {}),
        "qa_triage": qa_summary,
        "execution_results": execution_results,
        "self_healing_triage": healing_actions,
        "pipeline_status": "FAILED_NEEDS_TRIAGE" if healing_actions else "PASSED_READY_FOR_HUMAN_REVIEW",
    }

    out = Path(report_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(orchestration_report, indent=2), encoding="utf-8")
    return orchestration_report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="QA Master: End-to-end multi-agent QA orchestrator.")
    parser.add_argument("--repo", type=str, default="tgeving/jobtracker-backend", help="Source GitHub repository")
    parser.add_argument("--local-path", type=str, default="../jobtracker-backend", help="Local path to target repo")
    parser.add_argument("--pr", type=int, default=None, help="Specific PR number")
    parser.add_argument("--run-tests", action="store_true", help="Execute Pytest & Playwright regression suites")
    parser.add_argument("--open-pr", action="store_true", help="Open Human Review PR for generated tests")
    parser.add_argument("--report", type=str, default=None, help="Output report path (defaults to artifacts/<project>/qa_master_report.json)")
    parser.add_argument(
        "--project",
        default=None,
        help="Target project context key (e.g. jobtracker, holiday_inventory). Auto-detected from --repo if omitted.",
    )
    args = parser.parse_args()

    project_key = resolve_project(project=args.project, repo=args.repo)
    project_context_md = load_project_context(project_key)

    default_local_path = args.local_path
    if args.local_path == "../jobtracker-backend" and project_key == "holiday_inventory":
        default_local_path = "../holiday_inventory"

    resolved_report_path = args.report or f"artifacts/{project_key}/qa_master_report.json"

    local_target = None if args.pr else default_local_path
    report = execute_pipeline(
        repo_slug=args.repo,
        local_path=local_target,
        pr_number=args.pr,
        run_suites=args.run_tests,
        open_pr=args.open_pr,
        report_path=resolved_report_path,
        project_key=project_key,
    )
    print(json.dumps(report, indent=2))
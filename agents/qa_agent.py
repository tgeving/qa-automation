import argparse
import json
import os
from pathlib import Path
import subprocess
import urllib.request

from subagents.be_test_subagent import generate_pytest_spec
from subagents.fe_test_subagent import generate_playwright_spec
from subagents.manual_test_subagent import generate_manual_test_plan
from project_context import resolve_project, load_project_context


def inspect_existing_suites(
    api_dir: str | None = None,
    e2e_dir: str | None = None,
    project_key: str = "jobtracker",
) -> dict:
    """Scans existing tests/<project>/api and tests/<project>/e2e files to detect update targets and regression candidates."""
    resolved_api_dir = Path(api_dir) if api_dir else Path("tests") / project_key / "api"
    resolved_e2e_dir = Path(e2e_dir) if e2e_dir else Path("tests") / project_key / "e2e"

    api_files = sorted(str(p.as_posix()) for p in resolved_api_dir.glob("test_*.py")) if resolved_api_dir.exists() else []
    e2e_files = sorted(str(p.as_posix()) for p in resolved_e2e_dir.glob("*.spec.ts")) if resolved_e2e_dir.exists() else []
    return {
        "project": project_key,
        "existing_api_tests": api_files,
        "existing_e2e_tests": e2e_files,
    }


def select_regression_impact(handoff: dict, existing_suites: dict) -> dict:
    """Identifies impacted existing test files for the regression run and decides create vs. update."""
    domains = handoff.get("domains_impacted", {})
    impacted_api = existing_suites["existing_api_tests"] if domains.get("backend") else []
    impacted_e2e = existing_suites["existing_e2e_tests"] if domains.get("frontend") else []

    return {
        "be_action": "update_existing" if impacted_api else "create_new",
        "fe_action": "update_existing" if impacted_e2e else "create_new",
        "impacted_regression_files": impacted_api + impacted_e2e,
    }


def build_default_ac_from_handoff(handoff: dict, project_key: str = "jobtracker") -> list[dict]:
    items = []
    domains = handoff.get("domains_impacted", {})
    if domains.get("backend"):
        items.append({
            "id": "AC-BE-01",
            "layer": "api",
            "title": "Validate backend endpoint contract and status codes",
            "given": "FastAPI server and PostgreSQL database are reachable",
            "when": "Client sends valid and invalid requests to modified endpoints",
            "then": "API returns expected HTTP status codes and JSON payload",
            "risk_level": "high",
        })
    if domains.get("frontend"):
        items.append({
            "id": "AC-FE-01",
            "layer": "e2e",
            "title": "Validate frontend UI state and user interactions",
            "given": f"User loads {project_key} application UI in browser",
            "when": "User interacts with updated UI controls and modals",
            "then": "UI state updates accurately and reflects backend changes",
            "risk_level": "high",
        })
    items.append({
        "id": "AC-MAN-01",
        "layer": "manual",
        "title": "Verify responsive layout, modal styling, and edge-case UX",
        "given": "Updated feature is deployed locally or in staging",
        "when": "QA reviewer inspects visual alignment and error states",
        "then": "No layout regressions or unhandled console errors occur",
        "risk_level": "medium",
    })
    return items


def open_human_review_pr(
    pr_number: int,
    generated_files: list[str],
    regression_files: list[str],
    repo_slug: str = "tgeving/qa-automation",
    github_token: str | None = None,
    project_key: str = "jobtracker",
) -> dict:
    """Commits generated tests to a QA feature branch and opens a PR tagged for Human Review."""
    branch_name = f"qa/{project_key}/pr-{pr_number}-automated-tests"
    subprocess.run(["git", "config", "user.name", "qa-automation-agent"], check=False)
    subprocess.run(["git", "config", "user.email", "qa-automation-agent@users.noreply.github.com"], check=False)
    subprocess.run(["git", "checkout", "-b", branch_name], check=True)
    subprocess.run(["git", "add", *generated_files], check=True)
    subprocess.run(
        ["git", "commit", "-m", f"test(qa-agent): generate {project_key} automated tests for PR #{pr_number}"],
        check=True,
    )
    subprocess.run(["git", "push", "-u", "origin", branch_name], check=True)

    pr_body = (
        f"## QA Agent Automated Test Generation (`{project_key}` — Source PR #{pr_number})\n\n"
        f"### Generated / Updated Test Specs\n"
        + "\n".join(f"- `{f}`" for f in generated_files)
        + "\n\n### Impacted Regression Suite Selected\n"
        + ("\n".join(f"- `{f}`" for f in regression_files) or "- None (initial suite creation)")
        + "\n\n### Human Review Gate\n"
        "- [ ] Verified generated Pytest/Playwright assertions against Acceptance Criteria\n"
        "- [ ] Confirmed no brittle selectors or hardcoded secrets\n"
    )

    if not github_token:
        return {
            "branch": branch_name,
            "pr_status": "pushed_branch_ready_for_pr",
            "pr_title": f"[Human Review] test({project_key}): automated coverage for PR #{pr_number}",
            "pr_body": pr_body,
        }

    url = f"https://api.github.com/repos/{repo_slug}/pulls"
    payload = json.dumps({
        "title": f"[Human Review] test({project_key}): automated coverage for PR #{pr_number}",
        "head": branch_name,
        "base": "main",
        "body": pr_body,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {github_token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "qa-automation-agent",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        pr_data = json.loads(resp.read().decode("utf-8"))
        return {"branch": branch_name, "pr_url": pr_data.get("html_url")}


def triage_and_generate(
    handoff_path: str,
    open_pr: bool = False,
    github_token: str | None = None,
    project_key: str = "jobtracker",
    repo_slug: str = "tgeving/qa-automation",
) -> dict:
    handoff = json.loads(Path(handoff_path).read_text(encoding="utf-8"))
    resolved_project = resolve_project(project=project_key or handoff.get("project"), repo=handoff.get("repo"))
    _ = load_project_context(resolved_project)

    pr_number = int(handoff.get("pr_number", 0))
    ac_list = handoff.get("acceptance_criteria") or build_default_ac_from_handoff(handoff, project_key=resolved_project)

    existing_suites = inspect_existing_suites(project_key=resolved_project)
    regression_plan = select_regression_impact(handoff, existing_suites)

    be_acs = [ac for ac in ac_list if ac.get("layer") in ("api", "db")]
    fe_acs = [ac for ac in ac_list if ac.get("layer") in ("ui", "e2e")]
    manual_acs = [ac for ac in ac_list if ac.get("layer") == "manual"]

    generated_files = {}
    code_files_to_commit = []
    if be_acs:
        be_path = str(generate_pytest_spec(pr_number, be_acs, project_key=resolved_project).as_posix())
        generated_files["pytest"] = be_path
        code_files_to_commit.append(be_path)
    if fe_acs:
        fe_path = str(generate_playwright_spec(pr_number, fe_acs, project_key=resolved_project).as_posix())
        generated_files["playwright"] = fe_path
        code_files_to_commit.append(fe_path)
    if manual_acs:
        generated_files["manual_plan"] = str(
            generate_manual_test_plan(pr_number, manual_acs, project_key=resolved_project).as_posix()
        )

    result = {
        "project": resolved_project,
        "pr_number": pr_number,
        "triage_counts": {
            "automated_be_pytest": len(be_acs),
            "automated_fe_playwright": len(fe_acs),
            "manual_test_plan": len(manual_acs),
        },
        "existing_suites_consulted": existing_suites,
        "regression_selection": regression_plan,
        "generated_artifacts": generated_files,
        "human_review_required": True,
    }

    if open_pr and code_files_to_commit:
        result["pr_handoff"] = open_human_review_pr(
            pr_number,
            code_files_to_commit,
            regression_plan["impacted_regression_files"],
            repo_slug=repo_slug,
            github_token=github_token,
            project_key=resolved_project,
        )

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="QA Agent: triages AC, selects regression tests, and generates test PRs.")
    parser.add_argument("--handoff", type=str, default="artifacts/dev_handoff.json", help="Path to Master Dev Agent handoff JSON")
    parser.add_argument("--open-pr", action="store_true", help="Commit generated tests to a feature branch and open a Human Review PR")
    parser.add_argument("--repo", default=None, help="Source repository slug (used to infer project if --project is omitted)")
    parser.add_argument("--qa-repo", default="tgeving/qa-automation", help="Target QA repository for opening Human Review PRs")
    parser.add_argument(
        "--project",
        default=None,
        help="Target project context key (e.g. jobtracker, holiday_inventory). Auto-detected from --repo if omitted.",
    )
    args = parser.parse_args()

    project_key = resolve_project(project=args.project, repo=args.repo)
    _ = load_project_context(project_key)

    summary = triage_and_generate(
        args.handoff,
        open_pr=args.open_pr,
        github_token=os.getenv("GITHUB_TOKEN"),
        project_key=project_key,
        repo_slug=args.qa_repo,
    )
    print(json.dumps(summary, indent=2))
import argparse
import json
from pathlib import Path
import re
import subprocess
import urllib.request

from subagents.be_test_subagent import generate_pytest_spec
from subagents.fe_test_subagent import generate_playwright_spec
from subagents.manual_test_subagent import generate_manual_test_plan


def inspect_existing_suites(api_dir: str = "tests/api", e2e_dir: str = "tests/e2e") -> dict:
    """Scans existing tests/api and tests/e2e files to detect update targets and regression candidates."""
    api_files = sorted(str(p.as_posix()) for p in Path(api_dir).glob("test_*.py")) if Path(api_dir).exists() else []
    e2e_files = sorted(str(p.as_posix()) for p in Path(e2e_dir).glob("*.spec.ts")) if Path(e2e_dir).exists() else []
    return {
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


def build_default_ac_from_handoff(handoff: dict) -> list[dict]:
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
            "given": "User loads JobFinder Application Tracker in browser",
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
    repo_slug: str = "tgeving/jobtracker-qa-automation",
    github_token: str | None = None,
) -> dict:
    """Commits generated tests to a QA feature branch and opens a PR tagged for Human Review."""
    branch_name = f"qa/pr-{pr_number}-automated-tests"
    subprocess.run(["git", "checkout", "-b", branch_name], check=True)
    subprocess.run(["git", "add", *generated_files], check=True)
    subprocess.run(
        ["git", "commit", "-m", f"test(qa-agent): generate automated tests for PR #{pr_number}"],
        check=True,
    )
    subprocess.run(["git", "push", "-u", "origin", branch_name], check=True)

    pr_body = (
        f"## QA Agent Automated Test Generation (Source PR #{pr_number})\n\n"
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
            "pr_title": f"[Human Review] test(qa-agent): automated coverage for PR #{pr_number}",
            "pr_body": pr_body,
        }

    url = f"https://api.github.com/repos/{repo_slug}/pulls"
    payload = json.dumps({
        "title": f"[Human Review] test(qa-agent): automated coverage for PR #{pr_number}",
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
            "User-Agent": "jobtracker-qa-agent",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        pr_data = json.loads(resp.read().decode("utf-8"))
        return {"branch": branch_name, "pr_url": pr_data.get("html_url")}


def triage_and_generate(handoff_path: str, open_pr: bool = False, github_token: str | None = None) -> dict:
    handoff = json.loads(Path(handoff_path).read_text(encoding="utf-8"))
    pr_number = int(handoff.get("pr_number", 0))
    ac_list = handoff.get("acceptance_criteria") or build_default_ac_from_handoff(handoff)

    existing_suites = inspect_existing_suites()
    regression_plan = select_regression_impact(handoff, existing_suites)

    be_acs = [ac for ac in ac_list if ac.get("layer") in ("api", "db")]
    fe_acs = [ac for ac in ac_list if ac.get("layer") in ("ui", "e2e")]
    manual_acs = [ac for ac in ac_list if ac.get("layer") == "manual"]

    generated_files = {}
    code_files_to_commit = []
    if be_acs:
        be_path = str(generate_pytest_spec(pr_number, be_acs).as_posix())
        generated_files["pytest"] = be_path
        code_files_to_commit.append(be_path)
    if fe_acs:
        fe_path = str(generate_playwright_spec(pr_number, fe_acs).as_posix())
        generated_files["playwright"] = fe_path
        code_files_to_commit.append(fe_path)
    if manual_acs:
        generated_files["manual_plan"] = str(generate_manual_test_plan(pr_number, manual_acs).as_posix())

    result = {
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
            github_token=github_token,
        )

    return result


if __name__ == "__main__":
    import os

    parser = argparse.ArgumentParser(description="QA Agent: triages AC, selects regression tests, and generates test PRs.")
    parser.add_argument("--handoff", type=str, default="artifacts/dev_handoff.json", help="Path to Master Dev Agent handoff JSON")
    parser.add_argument("--open-pr", action="store_true", help="Commit generated tests to a feature branch and open a Human Review PR")
    args = parser.parse_args()

    summary = triage_and_generate(args.handoff, open_pr=args.open_pr, github_token=os.getenv("GITHUB_TOKEN"))
    print(json.dumps(summary, indent=2))
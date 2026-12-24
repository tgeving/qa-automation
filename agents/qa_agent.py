"""
QA Agent — Executes QA Architect placement decisions via BE/FE/Manual subagents,
determines targeted PR smoke vs. full regression execution scope, keeps
artifacts/<project>/TEST_PLAN.md updated from agents/templates/test_plan_template.md,
and opens an AI-Generated QA PR.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from project_context import resolve_project
from qa_architect import run_qa_architect
from subagents.be_test_subagent import apply_be_placement
from subagents.fe_test_subagent import apply_fe_placement

ROOT = Path(__file__).resolve().parent.parent
TEST_PLAN_TEMPLATE = ROOT / "agents" / "templates" / "test_plan_template.md"


def _git(*args: str) -> str:
    res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
    return res.stdout.strip()


def _normalize_repo_slug(raw_repo: str | None, fallback: str = "tgeving/qa-automation") -> str:
    value = str(raw_repo or fallback).strip()
    value = re.sub(r"^\[[^\]]*\]\([^)]*\)", "", value).strip()
    value = value.strip("[]()<> ")
    value = re.sub(r"^https?://(?:api\.)?github\.com/(?:repos/)?", "", value).strip("/")
    return value or fallback


def _has_real_acceptance_criteria(all_acs: list[dict[str, Any]]) -> bool:
    if not all_acs:
        return False
    for ac in all_acs:
        title = str(ac.get("title") or "").strip().lower()
        given = str(ac.get("given") or "").strip().lower()
        if "job records are displayed" in given or "jobs table" in given:
            continue
        if title and not title.startswith("verify frontend changes in pr #"):
            return True
        if given and "primary" not in given:
            return True
    return False


def determine_execution_mode(handoff: dict[str, Any], decisions: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Determines whether a code push warrants targeted PR tests or a full regression run:
      - Full regression: schema/migration changes, shared lib/ edits, >3 ACs, or PR merged/release event.
      - Targeted smoke: small scoped feature/bugfix PR with <=3 ACs.
    """
    event_name = str(handoff.get("event_name") or "").lower()
    changed_files = [str(f).lower() for f in handoff.get("changed_files", [])]
    touches_core = any(
        k in f for f in changed_files for k in ("schema", "migration", "model", "auth", "database", "main.py", "app.tsx")
    )

    if event_name in ("push", "merge", "release") or touches_core or len(decisions) > 3:
        return {
            "mode": "FULL_REGRESSION",
            "reason": "Core schema/entrypoint touched, merge/push event, or >3 Acceptance Criteria.",
        }
    return {
        "mode": "TARGETED_PR_SMOKE",
        "reason": "Scoped App PR change; run impacted test files first before full regression.",
    }


def _render_initial_test_plan(project: str) -> str:
    if TEST_PLAN_TEMPLATE.exists():
        return TEST_PLAN_TEMPLATE.read_text(encoding="utf-8").replace("{{project}}", project)
    return f"# Master Test Plan — `{project}`\n\nLiving test plan tracking both automated and manual coverage.\n"


def update_master_test_plan(
    project: str,
    app_repo: str,
    app_pr_number: int,
    decisions: list[dict[str, Any]],
    manual_acs: list[dict[str, Any]],
    execution_strategy: dict[str, Any],
) -> str:
    artifacts_dir = ROOT / "artifacts" / project
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    plan_path = artifacts_dir / "TEST_PLAN.md"

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    auto_lines = "\n".join(
        f"- `{d['ac_id']}` | **{d['layer']}** | `{d['action']}` → `{d['target_file']}` — {d['rationale']}"
        for d in decisions
    ) or "- No automated test updates in this run."

    manual_lines = "\n".join(
        f"- `{m.get('id', 'MANUAL')}` | **{m.get('title', 'Exploratory Check')}** — {m.get('description', '')}"
        for m in manual_acs
    ) or "- No manual-only checks required in this run."

    entry_block = (
        f"\n### Run Update — {timestamp} (`{app_repo}` App PR #{app_pr_number})\n"
        f"- **Execution Strategy:** `{execution_strategy['mode']}` ({execution_strategy['reason']})\n\n"
        f"#### Automated Coverage\n{auto_lines}\n\n"
        f"#### Manual / Exploratory Coverage\n{manual_lines}\n"
    )

    existing = plan_path.read_text(encoding="utf-8") if plan_path.exists() else _render_initial_test_plan(project)
    plan_path.write_text(existing.rstrip() + "\n" + entry_block, encoding="utf-8")
    return plan_path.relative_to(ROOT).as_posix()


def open_ai_generated_qa_pr(
    project: str,
    app_repo: str,
    app_pr_number: int,
    touched_files: list[str],
    placement_plan: dict[str, Any],
) -> dict[str, Any]:
    branch_name = f"ai-qa/{project}/app-pr-{app_pr_number}"
    pr_title = f"[AI-Generated QA][{project}] Tests for {app_repo} App PR #{app_pr_number}"

    _git("config", "user.name", os.getenv("GIT_AUTHOR_NAME", "qa-bot[bot]"))
    _git("config", "user.email", os.getenv("GIT_AUTHOR_EMAIL", "qa-bot[bot]@users.noreply.github.com"))

    _git("checkout", "-B", branch_name)
    for rel_path in sorted(set(touched_files)):
        _git("add", rel_path)

    staged = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=ROOT,
    )
    if staged.returncode == 0:
        return {
            "ai_qa_branch": branch_name,
            "ai_qa_pr_url": None,
            "status": "NO_CHANGES_TO_COMMIT",
        }

    _git("commit", "-m", f"test(ai-qa): add/update {project} tests for {app_repo}#{app_pr_number}")
    _git("push", "-u", "origin", branch_name, "--force")

    token = os.getenv("GITHUB_TOKEN")
    qa_repo = _normalize_repo_slug(os.getenv("QA_AUTOMATION_REPO"), "tgeving/qa-automation")
    if not token:
        return {"ai_qa_branch": branch_name, "ai_qa_pr_url": None, "status": "BRANCH_PUSHED_NO_TOKEN"}

    decisions_md = "\n".join(
        f"- `{d['action']}` → `{d['target_file']}` ({d['rationale']})"
        for d in placement_plan.get("decisions", [])
    )
    body = (
        f"## AI-Generated QA Automation PR\n\n"
        f"- **Project:** `{project}`\n"
        f"- **Triggering App PR:** `{app_repo}#{app_pr_number}`\n"
        f"- **QA Architect Placement Decisions:**\n{decisions_md or '- No automated test changes needed'}\n\n"
        f"> **Human Review Required:** This PR was automatically generated by the QA Agent pipeline. "
        f"Review locators, fixtures, and assertions before merging into `main`."
    )

    resp = requests.post(
        f"https://api.github.com/repos/{qa_repo}/pulls",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        json={"title": pr_title, "head": branch_name, "base": "main", "body": body},
        timeout=15,
    )
    resp.raise_for_status()
    pr_data = resp.json()
    pr_num = pr_data["number"]

    requests.post(
        f"https://api.github.com/repos/{qa_repo}/issues/{pr_num}/labels",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        json={"labels": ["ai-generated-qa", "needs-human-review"]},
        timeout=15,
    )

    return {
        "ai_qa_branch": branch_name,
        "ai_qa_pr_number": pr_num,
        "ai_qa_pr_url": pr_data["html_url"],
        "status": "AI_QA_PR_OPENED",
    }


def run_qa_agent(project: str, open_pr: bool = False) -> dict[str, Any]:
    artifacts_dir = ROOT / "artifacts" / project
    handoff_path = artifacts_dir / "dev_handoff.json"
    handoff = json.loads(handoff_path.read_text(encoding="utf-8")) if handoff_path.exists() else {}

    app_repo = _normalize_repo_slug(
        handoff.get("app_repo") or handoff.get("source_repo") or f"tgeving/{project}",
        f"tgeving/{project}",
    )
    app_pr_number = int(handoff.get("app_pr_number") or handoff.get("pr_number") or 0)

    all_acs = handoff.get("acceptance_criteria", [])
    has_real_acs = _has_real_acceptance_criteria(all_acs)
    manual_acs = [ac for ac in all_acs if ac.get("automatable") is False or ac.get("layer") == "manual"]
    acs_by_id = {
        (ac.get("id") or f"AC-{i}"): ac
        for i, ac in enumerate(all_acs, start=1)
    }

    agent_prompts = handoff.get("agent_prompts") or {}
    fe_diff_context = str(
        handoff.get("fe_diff")
        or agent_prompts.get("fe_dev_agent")
        or ""
    )

    placement_plan = run_qa_architect(project, handoff_path)
    decisions = placement_plan.get("decisions", [])
    execution_strategy = determine_execution_mode(handoff, decisions)
    touched_files: list[str] = []

    for decision in decisions:
        ac = acs_by_id.get(decision["ac_id"], {"id": decision["ac_id"]})
        if decision["layer"] == "backend":
            touched_files.extend(apply_be_placement(project, app_pr_number, ac, decision))
        else:
            touched_files.extend(
                apply_fe_placement(
                    project,
                    app_pr_number,
                    ac,
                    decision,
                    diff_context=fe_diff_context,
                )
            )

    test_plan_path = update_master_test_plan(
        project=project,
        app_repo=app_repo,
        app_pr_number=app_pr_number,
        decisions=decisions,
        manual_acs=manual_acs,
        execution_strategy=execution_strategy,
    )

    ai_qa_pr_info: dict[str, Any] = {}
    if open_pr and touched_files and has_real_acs:
        ai_qa_pr_info = open_ai_generated_qa_pr(
            project=project,
            app_repo=app_repo,
            app_pr_number=app_pr_number,
            touched_files=touched_files,
            placement_plan=placement_plan,
        )
    elif open_pr and touched_files and not has_real_acs:
        ai_qa_pr_info = {
            "ai_qa_branch": None,
            "ai_qa_pr_url": None,
            "status": "SKIPPED_FALLBACK_AC",
        }

    result = {
        "project": project,
        "app_repo": app_repo,
        "app_pr_number": app_pr_number,
        "execution_strategy": execution_strategy,
        "master_test_plan_path": test_plan_path,
        "placement_decisions": decisions,
        "manual_test_items": manual_acs,
        "touched_test_files": sorted(set(touched_files)),
        "ai_generated_qa_pr": ai_qa_pr_info,
        "human_review_required": True,
    }
    (artifacts_dir / "qa_triage_report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="QA Agent — Executes QA Architect Placement Plan")
    parser.add_argument("--project", default=None, help="Canonical project key")
    parser.add_argument("--repo", default=None, help="App repository slug")
    parser.add_argument("--open-pr", action="store_true", help="Open an AI-Generated QA PR in qa-automation")
    args = parser.parse_args()

    project = resolve_project(project=args.project, repo=args.repo)
    print(json.dumps(run_qa_agent(project=project, open_pr=args.open_pr), indent=2))


if __name__ == "__main__":
    main()
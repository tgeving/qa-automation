"""
QA Architect Agent — Suite Knowledge Holder & Placement Router.

Indexes existing Pytest API suites, Playwright E2E specs, and shared lib/ helpers
for a given project, loads CONVENTIONS.md + project domain markdown, and determines
per Acceptance Criterion whether to:
  1. update_existing_test
  2. append_to_existing_file (preferred whenever target file already exists)
  3. create_new_file (using domain-scoped <resource>.py and test_<resource>.py)
"""
from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any

from project_context import load_project_context, resolve_project

ROOT = Path(__file__).resolve().parent.parent


def _tokenize(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "when", "user", "can",
        "validate", "test", "api", "e2e", "spec", "backend", "changes", "pr",
    }
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in stop}


def _normalize_layer(ac: dict[str, Any]) -> str:
    raw_layer = (ac.get("layer") or ("frontend" if ac.get("domain") == "frontend" else "backend")).strip().lower()
    if raw_layer in {"backend", "api", "be"}:
        return "backend"
    if raw_layer in {"frontend", "e2e", "ui", "fe"}:
        return "frontend"
    return "backend"


def _infer_resource_slug(project: str, summary: str, ac_tokens: set[str]) -> str:
    lower_summary = summary.lower()
    if project == "jobtracker":
        if any(tok in lower_summary for tok in ("/api/jobs", "unemployment", "move_job", "job_id", "table_name")) or (
            ac_tokens & {"job", "jobs", "move", "unemployment"}
        ):
            return "jobs"
        if "scraper" in lower_summary or "scraper" in ac_tokens:
            return "scraper"
    if project == "holiday_inventory":
        for resource in ("bins", "items", "themes", "categories", "collections", "locations"):
            if f"/{resource}" in lower_summary or resource in ac_tokens:
                return resource
    tokens = sorted(ac_tokens)
    return tokens[0] if tokens else "core"


def index_python_suite(api_dir: Path) -> list[dict[str, Any]]:
    suites: list[dict[str, Any]] = []
    if not api_dir.exists():
        return suites

    for py_file in sorted(api_dir.glob("test_*.py")):
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        classes: list[dict[str, Any]] = []
        top_level_tests: list[str] = []
        fixtures: list[str] = []

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                methods = [
                    item.name
                    for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_")
                ]
                classes.append({"name": node.name, "tests": methods})
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_fixture = any(
                    (isinstance(d, ast.Name) and d.id == "fixture")
                    or (isinstance(d, ast.Attribute) and d.attr == "fixture")
                    for d in node.decorator_list
                )
                if is_fixture:
                    fixtures.append(node.name)
                elif node.name.startswith("test_"):
                    top_level_tests.append(node.name)

        all_tests = top_level_tests + [m for c in classes for m in c["tests"]]
        suites.append(
            {
                "file": py_file.relative_to(ROOT).as_posix(),
                "domain_tokens": sorted(_tokenize(py_file.stem + " " + " ".join(all_tests))),
                "classes": classes,
                "top_level_tests": top_level_tests,
                "fixtures": fixtures,
            }
        )
    return suites


def index_playwright_suite(e2e_dir: Path) -> list[dict[str, Any]]:
    suites: list[dict[str, Any]] = []
    if not e2e_dir.exists():
        return suites

    describe_re = re.compile(r"""test\.describe\(\s*['"`]([^'"`]+)['"`]""")
    test_re = re.compile(r"""\btest\(\s*['"`]([^'"`]+)['"`]""")

    for spec_file in sorted(e2e_dir.glob("*.spec.ts")):
        content = spec_file.read_text(encoding="utf-8")
        describes = describe_re.findall(content)
        tests = test_re.findall(content)
        suites.append(
            {
                "file": spec_file.relative_to(ROOT).as_posix(),
                "domain_tokens": sorted(_tokenize(spec_file.stem + " " + " ".join(describes + tests))),
                "describes": describes,
                "tests": tests,
            }
        )
    return suites


def index_shared_lib(lib_dir: Path) -> list[str]:
    if not lib_dir.exists():
        return []
    return sorted(p.relative_to(ROOT).as_posix() for p in lib_dir.rglob("*") if p.is_file())


def build_suite_inventory(project: str) -> dict[str, Any]:
    api_dir = ROOT / "tests" / project / "api"
    e2e_dir = ROOT / "tests" / project / "e2e"
    lib_dir = ROOT / "tests" / project / "lib"

    return {
        "project": project,
        "api_suites": index_python_suite(api_dir),
        "e2e_suites": index_playwright_suite(e2e_dir),
        "shared_lib_files": index_shared_lib(lib_dir),
    }


def decide_placement(
    project: str,
    handoff: dict[str, Any],
    inventory: dict[str, Any],
) -> dict[str, Any]:
    app_repo = handoff.get("app_repo") or handoff.get("source_repo") or f"tgeving/{project}"
    app_pr = int(handoff.get("app_pr_number") or handoff.get("pr_number") or 0)
    acs = handoff.get("acceptance_criteria", [])

    decisions: list[dict[str, Any]] = []
    for idx, ac in enumerate(acs, start=1):
        ac_id = ac.get("id") or f"AC-{idx}"
        layer = _normalize_layer(ac)
        summary = f"{ac.get('title', '')} {ac.get('description', '')} {ac.get('endpoint', '')} {ac.get('route', '')}"
        ac_tokens = _tokenize(summary)
        resource_slug = _infer_resource_slug(project, summary, ac_tokens)

        if layer == "backend":
            suites = inventory["api_suites"]
            preferred_file = f"tests/{project}/api/test_{resource_slug}.py"
            best_suite = next((s for s in suites if s["file"] == preferred_file), None)

            if not best_suite:
                best_score = 0
                for suite in suites:
                    score = len(ac_tokens & set(suite["domain_tokens"])) + (
                        2 if resource_slug in suite["file"] else 0
                    )
                    if score > best_score:
                        best_score = score
                        best_suite = suite

            target_lib = f"tests/{project}/lib/{resource_slug}.py"
            lib_helper = target_lib if target_lib not in inventory["shared_lib_files"] else None

            if best_suite and (ROOT / best_suite["file"]).exists():
                container = best_suite["classes"][0]["name"] if best_suite["classes"] else f"Test{resource_slug.capitalize()}"
                decisions.append(
                    {
                        "ac_id": ac_id,
                        "layer": "backend",
                        "resource": resource_slug,
                        "action": "append_to_existing_file",
                        "target_file": best_suite["file"],
                        "target_container": container,
                        "target_test_name": None,
                        "recommended_lib_helper": lib_helper,
                        "reusable_imports_or_fixtures": best_suite["fixtures"],
                        "rationale": f"Appending new test method to bottom of existing suite {best_suite['file']}.",
                    }
                )
            elif (ROOT / preferred_file).exists():
                decisions.append(
                    {
                        "ac_id": ac_id,
                        "layer": "backend",
                        "resource": resource_slug,
                        "action": "append_to_existing_file",
                        "target_file": preferred_file,
                        "target_container": f"Test{resource_slug.capitalize()}",
                        "target_test_name": None,
                        "recommended_lib_helper": lib_helper,
                        "reusable_imports_or_fixtures": [],
                        "rationale": f"Target file {preferred_file} already exists; appending new test method at bottom.",
                    }
                )
            else:
                decisions.append(
                    {
                        "ac_id": ac_id,
                        "layer": "backend",
                        "resource": resource_slug,
                        "action": "create_new_file",
                        "target_file": preferred_file,
                        "target_container": f"Test{resource_slug.capitalize()}",
                        "target_test_name": None,
                        "recommended_lib_helper": lib_helper,
                        "reusable_imports_or_fixtures": [],
                        "rationale": f"Creating resource-scoped suite {preferred_file} and helper {target_lib}.",
                    }
                )
        else:
            suites = inventory["e2e_suites"]
            best_suite = None
            best_score = 0
            for suite in suites:
                score = len(ac_tokens & set(suite["domain_tokens"]))
                if score > best_score:
                    best_score = score
                    best_suite = suite

            if not best_suite and suites:
                ui_core_tokens = {"modal", "form", "date", "table", "bucket", "edit", "add", "job", "row", "column"}
                if ac_tokens & ui_core_tokens:
                    best_suite = next(
                        (s for s in suites if "jobtracker" in s["file"].lower()),
                        suites[0],
                    )

            if best_suite and (ROOT / best_suite["file"]).exists():
                container = best_suite["describes"][0] if best_suite["describes"] else None
                decisions.append(
                    {
                        "ac_id": ac_id,
                        "layer": "frontend",
                        "resource": resource_slug,
                        "action": "append_to_existing_file",
                        "target_file": best_suite["file"],
                        "target_container": container,
                        "target_test_name": None,
                        "recommended_lib_helper": None,
                        "reusable_imports_or_fixtures": inventory["shared_lib_files"],
                        "rationale": f"Appending new Playwright test to bottom of existing spec {best_suite['file']}.",
                    }
                )
            else:
                domain_slug = resource_slug.replace("_", "-")
                lib_helper = (
                    f"tests/{project}/lib/uiHelpers.ts"
                    if not any(p.endswith("uiHelpers.ts") for p in inventory["shared_lib_files"])
                    else None
                )
                decisions.append(
                    {
                        "ac_id": ac_id,
                        "layer": "frontend",
                        "resource": resource_slug,
                        "action": "create_new_file",
                        "target_file": f"tests/{project}/e2e/{domain_slug}.spec.ts",
                        "target_container": f"{domain_slug.replace('-', ' ').title()} Suite",
                        "target_test_name": None,
                        "recommended_lib_helper": lib_helper,
                        "reusable_imports_or_fixtures": inventory["shared_lib_files"],
                        "rationale": "No existing E2E spec covers this UI domain; creating domain-scoped spec.",
                    }
                )

    artifacts_dir = ROOT / "artifacts" / project
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    inventory_path = artifacts_dir / "suite_inventory.json"
    inventory_path.write_text(json.dumps(inventory, indent=2), encoding="utf-8")

    conventions_loaded = ["agents/CONVENTIONS.md", f"agents/projects/{project}.md"]
    plan = {
        "project": project,
        "app_repo": app_repo,
        "app_pr_number": app_pr,
        "conventions_loaded": conventions_loaded,
        "suite_inventory_path": inventory_path.relative_to(ROOT).as_posix(),
        "decisions": decisions,
    }
    plan_path = artifacts_dir / "suite_placement_plan.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan


def run_qa_architect(project: str, handoff_path: Path | None = None) -> dict[str, Any]:
    _ = load_project_context(project)
    resolved_handoff_path = handoff_path or (ROOT / "artifacts" / project / "dev_handoff.json")
    handoff = json.loads(resolved_handoff_path.read_text(encoding="utf-8")) if resolved_handoff_path.exists() else {}
    inventory = build_suite_inventory(project)
    return decide_placement(project, handoff, inventory)


def main() -> None:
    parser = argparse.ArgumentParser(description="QA Architect — Suite Knowledge Holder & Placement Router")
    parser.add_argument("--project", default=None, help="Canonical project key (jobtracker | holiday_inventory)")
    parser.add_argument("--repo", default=None, help="App repository slug (e.g., tgeving/jobtracker-backend)")
    parser.add_argument("--handoff", default=None, help="Optional path to dev_handoff.json")
    args = parser.parse_args()

    project = resolve_project(project=args.project, repo=args.repo)
    plan = run_qa_architect(project, Path(args.handoff) if args.handoff else None)
    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
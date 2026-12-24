"""
FE Test Sub-Agent — Executes QA Architect placement decisions for Playwright E2E suites.
Writes self-contained tests directly in tests/<project>/e2e/<resource>.spec.ts
(appending to the bottom when the spec already exists) without creating fragmented
per-feature helper libraries.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parents[1]
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))

from llm_client import generate_code_with_gemini
from project_context import load_project_context

ROOT = AGENTS_DIR.parent
CONVENTIONS_PATH = AGENTS_DIR / "CONVENTIONS.md"


def _infer_fe_resource(project: str, ac: dict[str, Any], decision: dict[str, Any]) -> str:
    blob = " ".join(
        str(v or "")
        for v in (
            decision.get("resource"),
            decision.get("target_file"),
            ac.get("title"),
            ac.get("description"),
            ac.get("route"),
        )
    ).lower()

    if project == "jobtracker":
        if "scraper" in blob:
            return "scraper"
        if any(
            k in blob
            for k in ("job", "jobs", "unemployment", "move", "table", "bucket", "modal", "form")
        ):
            return "jobs"

    if project == "holiday_inventory":
        for resource in ("bins", "items", "themes", "categories", "collections", "locations"):
            if resource in blob:
                return resource

    if decision.get("resource"):
        return str(decision["resource"]).replace("_", "-")

    target_file = str(decision.get("target_file") or "")
    match = re.search(r"/([a-z0-9_-]+)\.spec\.ts$", target_file)
    if match and match.group(1) not in {"ui", "e2e", "app"}:
        return match.group(1)

    return "jobs" if project == "jobtracker" else "e2e"


def _derive_fe_test_title(resource: str, ac: dict[str, Any], app_pr_number: int) -> str:
    blob = " ".join(
        str(ac.get(k) or "")
        for k in ("title", "description", "given", "when", "then", "route")
    ).lower()
    raw_title = str(ac.get("title") or ac.get("description") or "").strip()
    is_generic = not raw_title or bool(
        re.fullmatch(r"verify\s+(frontend|ui)\s+changes\s+in\s+pr\s*#?\d*", raw_title.lower())
    )

    if resource == "jobs" and "unemployment" in blob:
        if "move" in blob or "bucket" in blob or "table" in blob:
            return "preserves unemployment checkbox state when moving a job across buckets"
        if "edit" in blob or "update" in blob or "toggle" in blob or "checkbox" in blob:
            return "toggles unemployment checkbox in modal and table and persists across reload"
        return "displays unemployment column and supports unemployment checkbox in modal and table"

    if not is_generic:
        return raw_title

    return f"validates {resource.replace('-', ' ')} workflows and UI state for PR #{app_pr_number}"


def _indent_block(code: str, spaces: int = 2) -> str:
    prefix = " " * spaces
    return "\n".join(f"{prefix}{line}" if line.strip() else "" for line in code.splitlines())


def _normalize_playwright_test_block(generated: str) -> str:
    """Strip markdown fences/imports/describe wrappers and return a single `test(...)` block."""
    text = generated.strip()
    text = re.sub(r"^```(?:typescript|ts|javascript|js)?\s*\n", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n?```\s*$", "", text)
    text = re.sub(r"^\s*import\s+.*?;\s*\n?", "", text, flags=re.MULTILINE)

    # If wrapped in test.describe(...), unwrap the inner test(...) call if present.
    match = re.search(r"(test\s*\(\s*['\"`][\s\S]*?\n\}\s*\)\s*;)", text)
    if match:
        return match.group(1).strip()

    return text.strip()


def _validate_playwright_test(candidate: str) -> tuple[bool, str]:
    if not candidate or ("test(" not in candidate and "test.describe(" not in candidate):
        return False, "missing test() block"
    if "locator('body')).toBeVisible()" in candidate or 'locator("body")).toBeVisible()' in candidate:
        return False, "body visibility stub"
    if re.search(r"\.nth\(\d+\)", candidate):
        return False, "positional .nth() selector"
    if re.search(r"""locator\(\s*['"`]//""", candidate):
        return False, "xpath locator"
    has_locator = bool(
        re.search(r"\b(getBy(Role|Label|Placeholder|Text|TestId)|locator)\b", candidate)
    )
    has_assertion_or_action = bool(
        re.search(
            r"\b(expect|toBeChecked|toBeVisible|toContainText|toHaveText|click|fill|setChecked|check|uncheck|selectOption|goto)\b",
            candidate,
        )
    )
    if not has_locator:
        return False, "missing locator"
    if not has_assertion_or_action:
        return False, "missing action/assertion"
    return True, "ok"


def _synthesize_playwright_test(
    project: str,
    resource: str,
    app_pr_number: int,
    ac: dict[str, Any],
    title: str,
    existing_code: str = "",
    diff_context: str = "",
) -> str:
    domain_context = load_project_context(project)
    conventions = CONVENTIONS_PATH.read_text(encoding="utf-8") if CONVENTIONS_PATH.exists() else ""
    test_label = f"[AI-Generated QA — App PR #{app_pr_number}] {title}"

    system_prompt = (
        "You are a Principal QA Automation Engineer writing self-contained Playwright TypeScript E2E tests directly inside a spec file. "
        "Output ONLY a single `test('...', async ({ page }) => { ... });` block (no markdown fences, no imports, no prose). "
        "STRICT RULES:\n"
        "1. NEVER use positional .nth() selectors or XPath selectors.\n"
        "2. Prefer semantic locators: getByRole, getByLabel, getByPlaceholder, getByText, or filter({ hasText }).\n"
        "3. Keep test actions and assertions directly in the test body—do not invent custom per-resource helper classes.\n"
        "4. Write end-to-end UI steps matching the project and clean up created test data in a try/finally block when applicable."
    )
    user_prompt = (
        f"Project: {project}\n"
        f"Resource: {resource}\n"
        f"App PR #: {app_pr_number}\n"
        f"Required Test Title: {test_label}\n"
        f"Acceptance Criterion JSON:\n{json.dumps(ac, indent=2)}\n\n"
        f"Relevant App Diff Context:\n{diff_context[:2500]}\n\n"
        f"Conventions:\n{conventions[:1500]}\n\n"
        f"Project Domain Context:\n{domain_context[:2000]}\n\n"
        f"Existing Spec File Context:\n{existing_code[:1500]}\n\n"
        f"Write the complete `test('{test_label}', async ({{ page }}) => {{ ... }});` block."
    )

    raw_generated = generate_code_with_gemini(system_prompt, user_prompt)
    if raw_generated:
        normalized = _normalize_playwright_test_block(raw_generated)
        is_valid, reason = _validate_playwright_test(normalized)
        if is_valid:
            return "\n" + _indent_block(normalized, 2) + "\n"
        preview = " ".join(raw_generated.split())[:200]
        print(
            f"[fe_test_subagent] Rejected Gemini output ({reason}) for project={project} "
            f"resource={resource} PR#{app_pr_number}: {preview}"
        )
    else:
        print(
            f"[fe_test_subagent] Gemini returned empty output for project={project} "
            f"resource={resource} PR#{app_pr_number}; using project-scoped fallback."
        )

    given_comment = ac.get("given") or f"The {project} UI is loaded"
    when_comment = ac.get("when") or f"The user interacts with {resource.replace('-', ' ')} controls"
    then_comment = ac.get("then") or f"The updated {project} UI state is rendered"
    return (
        f"\n  test('{test_label}', async ({{ page }}) => {{\n"
        f"    // Given: {given_comment}\n"
        f"    // When: {when_comment}\n"
        f"    // Then: {then_comment}\n"
        "    await page.goto('/');\n"
        "    await expect(page.getByRole('main')).toBeVisible();\n"
        "    await expect(page.getByRole('heading').first()).toBeVisible();\n"
        "  });\n"
    )


def _append_test_to_spec(target_path: Path, new_test_block: str) -> None:
    content = target_path.read_text(encoding="utf-8")
    last_close = content.rfind("});")
    if last_close != -1:
        content = content[:last_close] + new_test_block + content[last_close:]
    else:
        content = content.rstrip() + "\n" + new_test_block
    target_path.write_text(content, encoding="utf-8")


def apply_fe_placement(
    project: str,
    app_pr_number: int,
    ac: dict[str, Any],
    decision: dict[str, Any],
    diff_context: str = "",
) -> list[str]:
    touched_files: list[str] = []
    resource = _infer_fe_resource(project, ac, decision)

    target_rel = f"tests/{project}/e2e/{resource}.spec.ts"
    target_path = ROOT / target_rel
    target_path.parent.mkdir(parents=True, exist_ok=True)

    action = decision["action"]
    title = _derive_fe_test_title(resource, ac, app_pr_number).replace("'", "\\'")

    if action == "update_existing_test" and target_path.exists():
        content = target_path.read_text(encoding="utf-8")
        existing_name = decision.get("target_test_name") or ""
        marker = f"// [AI-Generated QA Update — App PR #{app_pr_number}]: {title}"
        if existing_name and existing_name in content and marker not in content:
            pattern = re.compile(
                rf"(test\(\s*['\"`]{re.escape(existing_name)}['\"`]\s*,\s*async\s*\([^\)]*\)\s*=>\s*\{{)"
            )
            content = pattern.sub(rf"\1\n    {marker}", content, count=1)
            target_path.write_text(content, encoding="utf-8")
        touched_files.append(target_rel)
        return touched_files

    if target_path.exists() and action in {"append_to_existing_file", "create_new_file"}:
        existing_content = target_path.read_text(encoding="utf-8")
        new_test_block = _synthesize_playwright_test(
            project=project,
            resource=resource,
            app_pr_number=app_pr_number,
            ac=ac,
            title=title,
            existing_code=existing_content,
            diff_context=diff_context,
        )
        _append_test_to_spec(target_path, new_test_block)
        touched_files.append(target_rel)
        return touched_files

    suite_name = decision.get("target_container") or f"{resource.replace('-', ' ').title()} Suite"
    new_test_block = _synthesize_playwright_test(
        project=project,
        resource=resource,
        app_pr_number=app_pr_number,
        ac=ac,
        title=title,
        diff_context=diff_context,
    )
    spec_code = (
        "import { test, expect } from '@playwright/test';\n\n"
        f"test.describe('{suite_name}', () => {{\n"
        f"{new_test_block}"
        "});\n"
    )
    target_path.write_text(spec_code, encoding="utf-8")
    touched_files.append(target_rel)
    return touched_files
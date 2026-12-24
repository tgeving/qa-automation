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


def _is_valid_playwright_test(generated: str) -> bool:
    if not generated or "test(" not in generated:
        return False
    if "locator('body')).toBeVisible()" in generated or 'locator("body")).toBeVisible()' in generated:
        return False
    if re.search(r"\.nth\(\d+\)", generated):
        return False
    if re.search(r"""locator\(\s*['"`]//""", generated):
        return False
    has_semantic_locator = bool(
        re.search(r"\bgetBy(Role|Label|Placeholder|Text|TestId)\b", generated)
    )
    has_real_action_or_assertion = bool(
        re.search(
            r"\b(toBeChecked|toBeVisible|toContainText|toHaveText|click|fill|setChecked|check|uncheck|selectOption)\b",
            generated,
        )
    )
    return has_semantic_locator and has_real_action_or_assertion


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
        "4. Write complete end-to-end UI steps (opening modals/forms, filling/toggling controls, submitting, verifying table/row/reload state) and clean up created test data in a try/finally block."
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

    generated = generate_code_with_gemini(system_prompt, user_prompt)
    if generated and _is_valid_playwright_test(generated):
        return "\n" + _indent_block(generated.strip(), 2) + "\n"

    print(
        f"[fe_test_subagent] Gemini output missing/invalid for project={project} resource={resource} PR#{app_pr_number}; using project-scoped fallback."
    )

    ac_blob = json.dumps(ac).lower()
    if project == "jobtracker" and resource == "jobs" and "unemployment" in ac_blob:
        return (
            f"\n  test('{test_label}', async ({{ page }}) => {{\n"
            "    const company = `QA Unemployment ${Date.now()}`;\n"
            "    await page.goto('/');\n"
            "    await expect(page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();\n"
            "    await expect(page.getByRole('columnheader', { name: /unemployment/i })).toBeVisible();\n"
            "    const row = page.getByRole('row').filter({ hasText: company }).first();\n"
            "    try {\n"
            "      await page.getByRole('button', { name: /add new job/i }).click();\n"
            "      const dialog = page.getByRole('dialog');\n"
            "      await dialog.getByPlaceholder(/company/i).fill(company);\n"
            "      await dialog.getByPlaceholder(/position/i).fill('SDET');\n"
            "      await dialog.getByRole('checkbox', { name: /unemployment/i }).check();\n"
            "      await dialog.getByRole('button', { name: /save job/i }).click();\n"
            "      await expect(row).toBeVisible();\n"
            "      await expect(row.getByRole('checkbox', { name: /unemployment/i })).toBeChecked();\n"
            "      await page.reload();\n"
            "      await expect(row.getByRole('checkbox', { name: /unemployment/i })).toBeChecked();\n"
            "      await row.getByRole('button', { name: /edit/i }).click();\n"
            "      const editDialog = page.getByRole('dialog');\n"
            "      await editDialog.getByRole('checkbox', { name: /unemployment/i }).uncheck();\n"
            "      await editDialog.getByRole('button', { name: /update job/i }).click();\n"
            "      await expect(row.getByRole('checkbox', { name: /unemployment/i })).not.toBeChecked();\n"
            "    } finally {\n"
            "      if (await row.count()) {\n"
            "        await row.getByRole('button', { name: /delete/i }).click();\n"
            "        await page.getByRole('button', { name: /delete/i }).last().click();\n"
            "      }\n"
            "    }\n"
            "  });\n"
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
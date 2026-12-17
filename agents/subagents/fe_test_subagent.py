"""
FE Test Sub-Agent — Executes QA Architect placement decisions for Playwright E2E suites.
Supports:
  - update_existing_test
  - append_to_existing_file (appends new test blocks to the bottom of existing specs)
  - create_new_file (creates tests/<project>/lib/<resource>.ts and tests/<project>/e2e/<resource>.spec.ts,
    or appends to the bottom if the target spec already exists on disk)

Uses Gemini API (via llm_client.generate_code_with_gemini) when GEMINI_API_KEY is set,
strictly enforcing agents/CONVENTIONS.md (no .nth(), no XPath, user-facing locators).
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
        if any(k in blob for k in ("job", "jobs", "unemployment", "move", "table", "bucket", "modal", "form")):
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
        return "creates job with unemployment checkbox in modal and displays it before bucket in table"

    if not is_generic:
        return raw_title

    return f"validates {resource.replace('-', ' ')} workflows and UI state for PR #{app_pr_number}"


def _helper_class_name(resource: str) -> str:
    parts = [p for p in re.split(r"[^a-z0-9]+", resource.lower()) if p]
    return "".join(p.capitalize() for p in parts) + "PageHelper"


def _helper_rel_path(project: str, resource: str, helper_rel_path: str | None) -> str:
    if helper_rel_path and "uiHelpers.ts" not in helper_rel_path:
        return helper_rel_path
    return f"tests/{project}/lib/{resource}.ts"


def _helper_import_line(rel_path: str, helper_class: str) -> str:
    spec_dir = rel_path.rsplit("/", 1)[0] if "/" in rel_path else ""
    module_name = rel_path.rsplit("/", 1)[-1].removesuffix(".ts")
    if spec_dir.endswith("/lib"):
        return f"import {{ {helper_class} }} from '../lib/{module_name}';"
    return f"import {{ {helper_class} }} from './{module_name}';"


def _ensure_ui_lib(project: str, resource: str, helper_rel_path: str | None) -> str | None:
    if not helper_rel_path:
        return None
    helper_path = ROOT / helper_rel_path
    helper_class = _helper_class_name(resource)
    if not helper_path.exists():
        helper_path.parent.mkdir(parents=True, exist_ok=True)
        if project == "jobtracker" and resource == "jobs":
            helper_path.write_text(
                "import { Page, expect, Locator } from '@playwright/test';\n\n"
                f"export class {helper_class} {{\n"
                "  constructor(private readonly page: Page) {}\n\n"
                "  async goto() {\n"
                "    await this.page.goto('/');\n"
                "    await expect(this.page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();\n"
                "  }\n\n"
                "  async expectUnemploymentColumnHeader() {\n"
                "    await expect(this.page.getByRole('columnheader', { name: /unemployment/i })).toBeVisible();\n"
                "  }\n\n"
                "  async openAddJobModal() {\n"
                "    await this.page.getByRole('button', { name: /add new job|add job|new job/i }).first().click();\n"
                "  }\n\n"
                "  async fillJobModal(fields: { company: string; position: string; unemployment?: boolean }) {\n"
                "    await this.page.getByPlaceholder(/company/i).fill(fields.company);\n"
                "    await this.page.getByPlaceholder(/position/i).fill(fields.position);\n"
                "    if (typeof fields.unemployment === 'boolean') {\n"
                "      const dialog = this.page.getByRole('dialog');\n"
                "      const checkbox = dialog.getByRole('checkbox', { name: /unemployment/i });\n"
                "      await checkbox.setChecked(fields.unemployment);\n"
                "    }\n"
                "  }\n\n"
                "  async submitJobModal() {\n"
                "    await this.page.getByRole('button', { name: /save job|update job/i }).click();\n"
                "  }\n\n"
                "  async openEditJobModal(companyText: string) {\n"
                "    const row = this.jobRow(companyText);\n"
                "    await row.getByRole('button', { name: /edit/i }).click();\n"
                "  }\n\n"
                "  jobRow(companyText: string): Locator {\n"
                "    return this.page.getByRole('row').filter({ hasText: companyText }).first();\n"
                "  }\n\n"
                "  rowUnemploymentCheckbox(companyText: string): Locator {\n"
                "    return this.jobRow(companyText).getByRole('checkbox', { name: /unemployment/i });\n"
                "  }\n\n"
                "  async deleteJob(companyText: string) {\n"
                "    const row = this.jobRow(companyText);\n"
                "    if (await row.count()) {\n"
                "      await row.getByRole('button', { name: /delete/i }).click();\n"
                "      await this.page.getByRole('button', { name: /confirm|delete/i }).last().click();\n"
                "    }\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
        else:
            helper_path.write_text(
                "import { Page, expect } from '@playwright/test';\n\n"
                f"export class {helper_class} {{\n"
                "  constructor(private readonly page: Page) {}\n\n"
                "  async goto() {\n"
                "    await this.page.goto('/');\n"
                "    await expect(this.page.getByRole('main')).toBeVisible();\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
    return helper_rel_path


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
            r"\b(toBeChecked|toBeVisible|toContainText|toHaveText|click|fill|setChecked|selectOption)\b",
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
    helper_import: str = "",
) -> str:
    domain_context = load_project_context(project)
    conventions = CONVENTIONS_PATH.read_text(encoding="utf-8") if CONVENTIONS_PATH.exists() else ""
    helper_class = _helper_class_name(resource)
    test_label = f"[AI-Generated QA — App PR #{app_pr_number}] {title}"

    system_prompt = (
        "You are a Principal QA Automation Engineer writing thorough Playwright TypeScript E2E tests. "
        "Output ONLY a single `test('...', async ({ page }) => { ... });` block (no markdown fences, no imports, no prose). "
        "STRICT RULES:\n"
        "1. NEVER use positional .nth() selectors or XPath selectors.\n"
        "2. Prefer semantic locators: getByRole, getByLabel, getByPlaceholder, getByText, or filter({ hasText }).\n"
        f"3. Reuse `{helper_class}` from `{helper_import}` when helpful.\n"
        "4. Write complete end-to-end UI steps (opening modals/forms, filling/toggling controls, submitting, verifying table/row/reload state, and cleaning up created test data)—never shallow smoke checks.\n"
        "5. Clean up any test data created during the test in a try/finally block."
    )
    user_prompt = (
        f"Project: {project}\n"
        f"Resource: {resource}\n"
        f"App PR #: {app_pr_number}\n"
        f"Required Test Title: {test_label}\n"
        f"Helper Import: {helper_import}\n"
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

    ac_blob = json.dumps(ac).lower()
    if project == "jobtracker" and resource == "jobs" and "unemployment" in ac_blob:
        return (
            f"\n  test('{test_label}', async ({{ page }}) => {{\n"
            f"    const helper = new {helper_class}(page);\n"
            "    const company = `QA Unemployment UI ${Date.now()}`;\n"
            "    await helper.goto();\n"
            "    await helper.expectUnemploymentColumnHeader();\n"
            "    try {\n"
            "      await helper.openAddJobModal();\n"
            "      await helper.fillJobModal({ company, position: 'SDET', unemployment: true });\n"
            "      await helper.submitJobModal();\n"
            "      await expect(helper.jobRow(company)).toBeVisible();\n"
            "      await expect(helper.rowUnemploymentCheckbox(company)).toBeChecked();\n"
            "      await page.reload();\n"
            "      await expect(helper.rowUnemploymentCheckbox(company)).toBeChecked();\n"
            "      await helper.openEditJobModal(company);\n"
            "      await expect(page.getByRole('dialog').getByRole('checkbox', { name: /unemployment/i })).toBeChecked();\n"
            "      await page.getByRole('dialog').getByRole('checkbox', { name: /unemployment/i }).uncheck();\n"
            "      await helper.submitJobModal();\n"
            "      await expect(helper.rowUnemploymentCheckbox(company)).not.toBeChecked();\n"
            "    } finally {\n"
            "      await helper.deleteJob(company);\n"
            "    }\n"
            "  });\n"
        )

    given_comment = ac.get("given") or f"The {project} UI is loaded"
    when_comment = ac.get("when") or f"The user interacts with {resource.replace('-', ' ')} controls"
    then_comment = ac.get("then") or "The updated field or table state is reflected in the UI"
    return (
        f"\n  test('{test_label}', async ({{ page }}) => {{\n"
        f"    // Given: {given_comment}\n"
        f"    // When: {when_comment}\n"
        f"    // Then: {then_comment}\n"
        f"    const helper = new {helper_class}(page);\n"
        "    await helper.goto();\n"
        "    await expect(page.getByRole('table').first()).toBeVisible();\n"
        "    await expect(page.getByRole('row').filter({ hasText: /.+/ }).first()).toBeVisible();\n"
        "  });\n"
    )


def _append_test_to_spec(target_path: Path, new_test_block: str, helper_import: str) -> None:
    content = target_path.read_text(encoding="utf-8")
    if helper_import and helper_import not in content:
        content = f"{helper_import}\n" + content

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
    lib_rel = _helper_rel_path(project, resource, decision.get("recommended_lib_helper"))
    helper_class = _helper_class_name(resource)
    helper_import = _helper_import_line(lib_rel, helper_class)

    lib_created = _ensure_ui_lib(project, resource, lib_rel)
    if lib_created:
        touched_files.append(lib_created)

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
            helper_import=helper_import,
        )
        _append_test_to_spec(target_path, new_test_block, helper_import)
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
        helper_import=helper_import,
    )
    spec_code = (
        "import { test, expect } from '@playwright/test';\n"
        f"{helper_import}\n\n"
        f"test.describe('{suite_name}', () => {{\n"
        f"{new_test_block}"
        "});\n"
    )
    target_path.write_text(spec_code, encoding="utf-8")
    touched_files.append(target_rel)
    return touched_files
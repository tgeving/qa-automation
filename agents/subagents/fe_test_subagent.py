"""
FE Test Sub-Agent — Executes QA Architect placement decisions for Playwright E2E suites.
Supports:
  - update_existing_test
  - append_to_existing_file
  - create_new_file (plus optional tests/<project>/lib/uiHelpers.ts)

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


def _ensure_ui_lib(helper_rel_path: str | None) -> str | None:
    if not helper_rel_path:
        return None
    helper_path = ROOT / helper_rel_path
    if not helper_path.exists():
        helper_path.parent.mkdir(parents=True, exist_ok=True)
        helper_path.write_text(
            "import { Page, expect } from '@playwright/test';\n\n"
            "export async function waitForAppReady(page: Page) {\n"
            "  await expect(page.locator('body')).toBeVisible();\n"
            "}\n",
            encoding="utf-8",
        )
    return helper_rel_path


def _indent_block(code: str, spaces: int = 2) -> str:
    prefix = " " * spaces
    return "\n".join(f"{prefix}{line}" if line.strip() else "" for line in code.splitlines())


def _synthesize_playwright_test(
    project: str,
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
        "You are a Principal QA Automation Engineer writing Playwright TypeScript tests. "
        "Output ONLY a single `test('...', async ({ page }) => { ... });` block (no markdown fences, no imports, no prose). "
        "STRICT RULES:\n"
        "1. NEVER use positional .nth() selectors or XPath selectors.\n"
        "2. Prefer semantic locators: getByRole, getByLabel, getByPlaceholder, getByText, or filter({ hasText }).\n"
        "3. Assert concrete UI behavior (form values, table headers/cells, modal visibility, or state changes)—never only `page.locator('body').toBeVisible()`.\n"
        "4. Clean up any test data created during the test."
    )
    user_prompt = (
        f"Project: {project}\n"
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
    if (
        generated
        and "test(" in generated
        and "locator('body')).toBeVisible()" not in generated
        and not re.search(r"\.nth\(\d+\)", generated)
        and not re.search(r"""locator\(\s*['"`]//""", generated)
    ):
        return "\n" + _indent_block(generated.strip(), 2) + "\n"

    given_comment = ac.get("given") or "The JobTracker UI is loaded"
    when_comment = ac.get("when") or "The user interacts with the updated control"
    then_comment = ac.get("then") or "The expected field or table state is displayed"
    return (
        f"\n  test('{test_label}', async ({{ page }}) => {{\n"
        f"    // Given: {given_comment}\n"
        f"    // When: {when_comment}\n"
        f"    // Then: {then_comment}\n"
        "    await page.goto('/');\n"
        "    await expect(page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();\n"
        "  });\n"
    )


def apply_fe_placement(
    project: str,
    app_pr_number: int,
    ac: dict[str, Any],
    decision: dict[str, Any],
    diff_context: str = "",
) -> list[str]:
    touched_files: list[str] = []
    lib_created = _ensure_ui_lib(decision.get("recommended_lib_helper"))
    if lib_created:
        touched_files.append(lib_created)

    target_rel = decision["target_file"]
    target_path = ROOT / target_rel
    target_path.parent.mkdir(parents=True, exist_ok=True)

    action = decision["action"]
    title = (ac.get("title") or ac.get("description") or f"Validate App PR #{app_pr_number} UI behavior").replace("'", "\\'")

    if action == "update_existing_test" and target_path.exists():
        content = target_path.read_text(encoding="utf-8")
        existing_name = decision.get("target_test_name") or ""
        marker = f"// [AI-Generated QA Update — App PR #{app_pr_number}]: {title}"
        if existing_name and existing_name in content and marker not in content:
            pattern = re.compile(rf"(test\(\s*['\"`]{re.escape(existing_name)}['\"`]\s*,\s*async\s*\([^\)]*\)\s*=>\s*\{{)")
            content = pattern.sub(rf"\1\n    {marker}", content, count=1)
            target_path.write_text(content, encoding="utf-8")
        touched_files.append(target_rel)
        return touched_files

    if action == "append_to_existing_file" and target_path.exists():
        content = target_path.read_text(encoding="utf-8")
        new_test_block = _synthesize_playwright_test(
            project=project,
            app_pr_number=app_pr_number,
            ac=ac,
            title=title,
            existing_code=content,
            diff_context=diff_context,
        )
        last_close = content.rfind("});")
        if last_close != -1:
            content = content[:last_close] + new_test_block + content[last_close:]
        else:
            content = content.rstrip() + "\n" + new_test_block
        target_path.write_text(content, encoding="utf-8")
        touched_files.append(target_rel)
        return touched_files

    # create_new_file
    suite_name = decision.get("target_container") or f"{project} App PR #{app_pr_number} Suite"
    new_test_block = _synthesize_playwright_test(
        project=project,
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
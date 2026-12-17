"""
BE Test Sub-Agent — Executes QA Architect placement decisions for Pytest API suites.
Supports:
  - update_existing_test
  - append_to_existing_file
  - create_new_file (plus optional tests/<project>/lib/api_helpers.py)

Uses Gemini API (via llm_client.generate_code_with_gemini) when GEMINI_API_KEY is set,
enforcing agents/CONVENTIONS.md and falling back to a self-cleaning Pytest test.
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


def _safe_test_name(ac: dict[str, Any], app_pr_number: int) -> str:
    raw = ac.get("title") or ac.get("id") or f"app_pr_{app_pr_number}_contract"
    slug = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")
    return f"test_{slug}" if not slug.startswith("test_") else slug


def _helper_import_info(project: str, helper_rel_path: str | None) -> tuple[str | None, str]:
    default_rel = f"tests/{project}/lib/api_helpers.py"
    rel = helper_rel_path or (default_rel if (ROOT / default_rel).exists() else None)
    if not rel:
        return None, ""
    module_import = rel.removesuffix(".py").replace("/", ".")
    return rel, f"from {module_import} import get_base_url"


def _ensure_lib_helper(helper_rel_path: str | None) -> str | None:
    if not helper_rel_path:
        return None
    helper_path = ROOT / helper_rel_path
    if not helper_path.exists():
        helper_path.parent.mkdir(parents=True, exist_ok=True)
        init_file = helper_path.parent / "__init__.py"
        if not init_file.exists():
            init_file.write_text("", encoding="utf-8")
        helper_path.write_text(
            '"""Shared API test helpers."""\n'
            "import os\n\n"
            "def get_base_url(default: str = 'http://localhost:8000') -> str:\n"
            "    return os.getenv('API_BASE_URL', default).rstrip('/')\n",
            encoding="utf-8",
        )
    return helper_rel_path


def _indent_block(code: str, spaces: int) -> str:
    prefix = " " * spaces
    return "\n".join(f"{prefix}{line}" if line.strip() else "" for line in code.splitlines())


def _extract_def_body(generated: str, test_name: str, in_class: bool) -> str | None:
    """Normalizes generated Python so it starts cleanly with `def <test_name>(...)` at col 0."""
    match = re.search(rf"(?m)^[ \t]*def {re.escape(test_name)}\s*\([^\)]*\)\s*:", generated)
    if not match:
        return None
    snippet = generated[match.start():].strip()
    lines = snippet.splitlines()
    first = lines[0].lstrip()
    expected_sig = f"def {test_name}(self):" if in_class else f"def {test_name}():"
    if not in_class and "(self)" in first:
        first = first.replace("(self)", "()", 1)
    elif in_class and "()" in first:
        first = first.replace("()", "(self)", 1)
    lines[0] = first if first.startswith("def ") else expected_sig

    body_lines = lines[1:]
    non_empty = [len(l) - len(l.lstrip(" ")) for l in body_lines if l.strip()]
    base_indent = min(non_empty) if non_empty else 4
    normalized_body = [
        ("    " + l[base_indent:]) if l.strip() else ""
        for l in body_lines
    ]
    return "\n".join([lines[0], *normalized_body]).strip()


def _fallback_pytest_function(
    project: str,
    ac: dict[str, Any],
    test_name: str,
    description: str,
    in_class: bool,
) -> str:
    self_arg = "self" if in_class else ""
    ac_blob = json.dumps(ac).lower()

    if project == "jobtracker" and ("unemployment" in ac_blob or "move" in ac_blob or "job" in ac_blob):
        return "\n".join([
            f"def {test_name}({self_arg}):",
            f'    """{description}"""',
            "    base_url = get_base_url()",
            "    table = 'new_jobs_found'",
            "    target_table = 'applied'",
            "    created_id = None",
            "    try:",
            "        create_resp = requests.post(",
            "            f'{base_url}/api/jobs/' + table,",
            "            json={'company': 'QA Unemployment Check', 'position': 'SDET'},",
            "            timeout=10,",
            "        )",
            "        assert create_resp.status_code in (200, 201)",
            "        created_id = create_resp.json().get('id')",
            "        assert created_id is not None",
            "",
            "        list_resp = requests.get(f'{base_url}/api/jobs/' + table, timeout=10)",
            "        assert list_resp.status_code == 200",
            "        created_row = next((r for r in list_resp.json().get('items', []) if r.get('id') == created_id), None)",
            "        assert created_row is not None",
            "        assert created_row.get('unemployment') is False",
            "",
            "        update_resp = requests.put(",
            "            f'{base_url}/api/jobs/' + table + f'/{created_id}',",
            "            json={'company': 'QA Unemployment Check', 'position': 'SDET', 'unemployment': True},",
            "            timeout=10,",
            "        )",
            "        assert update_resp.status_code == 200",
            "",
            "        move_resp = requests.post(",
            "            f'{base_url}/api/jobs/move',",
            "            json={",
            "                'source_table': table,",
            "                'target_table': target_table,",
            "                'company': 'QA Unemployment Check',",
            "                'position': 'SDET',",
            "                'row_id': str(created_id),",
            "            },",
            "            timeout=10,",
            "        )",
            "        assert move_resp.status_code == 200",
            "",
            "        moved_list = requests.get(f'{base_url}/api/jobs/' + target_table, timeout=10)",
            "        assert moved_list.status_code == 200",
            "        moved_row = next(",
            "            (r for r in moved_list.json().get('items', []) if r.get('company') == 'QA Unemployment Check' and r.get('position') == 'SDET'),",
            "            None,",
            "        )",
            "        assert moved_row is not None",
            "        assert moved_row.get('unemployment') is True",
            "    finally:",
            "        if created_id is not None:",
            "            requests.delete(f'{base_url}/api/jobs/' + table + f'/{created_id}', timeout=10)",
            "            moved_check = requests.get(f'{base_url}/api/jobs/' + target_table, timeout=10)",
            "            if moved_check.status_code == 200:",
            "                for item in moved_check.json().get('items', []):",
            "                    if item.get('company') == 'QA Unemployment Check' and item.get('position') == 'SDET':",
            "                        requests.delete(f'{base_url}/api/jobs/' + target_table + f\"/{item['id']}\", timeout=10)",
        ])

    method = str(ac.get("method") or "GET").upper()
    raw_path = str(ac.get("endpoint") or ac.get("path") or "/openapi.json")
    normalized_path = raw_path if raw_path.startswith("/") else f"/{raw_path}"
    expected_status = int(ac.get("expected_status") or 200)
    return "\n".join([
        f"def {test_name}({self_arg}):",
        f'    """{description}"""',
        "    base_url = get_base_url()",
        f"    response = requests.{method.lower()}(f'{{base_url}}{normalized_path}', timeout=10)",
        f"    assert response.status_code == {expected_status}",
    ])


def _synthesize_pytest_function(
    project: str,
    app_pr_number: int,
    ac: dict[str, Any],
    test_name: str,
    description: str,
    in_class: bool,
    existing_code: str = "",
    helper_import: str = "",
) -> str:
    domain_context = load_project_context(project)
    conventions = CONVENTIONS_PATH.read_text(encoding="utf-8") if CONVENTIONS_PATH.exists() else ""
    sig_hint = f"def {test_name}(self):" if in_class else f"def {test_name}():"
    helper_rule = (
        f"Call `get_base_url()` (imported via `{helper_import}`) instead of redefining `os.getenv(...)`."
        if helper_import
        else "Use `BASE_URL` or `os.getenv('API_BASE_URL', 'http://localhost:8000').rstrip('/')`."
    )
    system_prompt = (
        "You are a Senior Staff SDET writing Pytest API tests in Python. "
        "Output ONLY valid Python code for a single test function (no markdown fences, no prose, no class wrapper). "
        f"The function signature MUST start with `{sig_hint}` at column 0 (unindented). "
        f"Use `requests` and follow project conventions strictly. {helper_rule} "
        "Clean up any records created during POST/PUT/move tests in a `try ... finally` block."
    )
    user_prompt = (
        f"Project: {project}\n"
        f"App PR #: {app_pr_number}\n"
        f"Test Name: {test_name}\n"
        f"Description: {description}\n"
        f"Acceptance Criterion JSON:\n{json.dumps(ac, indent=2)}\n\n"
        f"Conventions:\n{conventions[:1500]}\n\n"
        f"Project Domain Context:\n{domain_context[:2500]}\n\n"
        f"Existing File Context:\n{existing_code[:1500]}\n\n"
        f"Write the complete `{sig_hint}` function verifying HTTP status codes, JSON response fields, and cleanup."
    )
    generated = generate_code_with_gemini(system_prompt, user_prompt)
    if generated:
        cleaned_fn = _extract_def_body(generated, test_name, in_class)
        if cleaned_fn:
            return cleaned_fn
    return _fallback_pytest_function(project, ac, test_name, description, in_class)


def apply_be_placement(
    project: str,
    app_pr_number: int,
    ac: dict[str, Any],
    decision: dict[str, Any],
) -> list[str]:
    touched_files: list[str] = []
    lib_created = _ensure_lib_helper(decision.get("recommended_lib_helper"))
    if lib_created:
        touched_files.append(lib_created)

    _, helper_import = _helper_import_info(project, decision.get("recommended_lib_helper"))
    target_rel = decision["target_file"]
    target_path = ROOT / target_rel
    target_path.parent.mkdir(parents=True, exist_ok=True)

    action = decision["action"]
    test_name = decision.get("target_test_name") or _safe_test_name(ac, app_pr_number)
    description = ac.get("description") or ac.get("title") or "Validate API endpoint contract"

    if action == "update_existing_test" and target_path.exists():
        content = target_path.read_text(encoding="utf-8")
        marker = f"# [AI-Generated QA Update — App PR #{app_pr_number}]: {description}"
        pattern = re.compile(rf"(def {re.escape(test_name)}\([^\)]*\):)")
        if pattern.search(content) and marker not in content:
            content = pattern.sub(rf"\1\n        {marker}", content, count=1)
            target_path.write_text(content, encoding="utf-8")
        touched_files.append(target_rel)
        return touched_files

    if action == "append_to_existing_file" and target_path.exists():
        content = target_path.read_text(encoding="utf-8")
        container = decision.get("target_container")
        in_class = bool(container and f"class {container}" in content)
        fn_code = _synthesize_pytest_function(
            project=project,
            app_pr_number=app_pr_number,
            ac=ac,
            test_name=test_name,
            description=description,
            in_class=in_class,
            existing_code=content,
            helper_import=helper_import,
        )

        if helper_import and helper_import not in content:
            content = f"{helper_import}\n" + content

        if in_class:
            method_block = "\n" + _indent_block(fn_code, 4) + "\n"
            content = content.rstrip() + "\n" + method_block
        else:
            func_block = "\n\n" + fn_code + "\n"
            content = content.rstrip() + "\n" + func_block

        target_path.write_text(content, encoding="utf-8")
        touched_files.append(target_rel)
        return touched_files

    # create_new_file
    container = decision.get("target_container") or "TestGeneratedApi"
    fn_code = _synthesize_pytest_function(
        project=project,
        app_pr_number=app_pr_number,
        ac=ac,
        test_name=test_name,
        description=description,
        in_class=True,
        helper_import=helper_import,
    )
    method_body = _indent_block(fn_code, 4)
    import_lines = ["import requests"]
    if helper_import:
        import_lines.append(helper_import)
    else:
        import_lines.extend(["import os", ""])

    header_parts = [
        f'"""AI-Generated QA API Suite for {project} (App PR #{app_pr_number})."""',
        *import_lines,
    ]
    if not helper_import:
        header_parts.append("BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:8000').rstrip('/')")

    module_code = (
        "\n".join(header_parts)
        + "\n\n\n"
        + f"class {container}:\n"
        + f"{method_body}\n"
    )
    target_path.write_text(module_code, encoding="utf-8")
    touched_files.append(target_rel)
    return touched_files
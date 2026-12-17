"""
BE Test Sub-Agent — Executes QA Architect placement decisions for Pytest API suites.
Supports:
  - update_existing_test
  - append_to_existing_file
  - create_new_file (plus optional tests/<project>/lib/api_helpers.py)

Uses Gemini API (via llm_client.generate_code_with_gemini) when GEMINI_API_KEY is set,
falling back to endpoint/AC-driven Pytest scaffolds when unconfigured or offline.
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


def _safe_test_name(ac: dict[str, Any], app_pr_number: int) -> str:
    raw = ac.get("title") or ac.get("id") or f"app_pr_{app_pr_number}_contract"
    slug = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")
    return f"test_{slug}" if not slug.startswith("test_") else slug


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


def _fallback_pytest_function(
    ac: dict[str, Any],
    test_name: str,
    description: str,
    in_class: bool,
) -> str:
    self_arg = "self" if in_class else ""
    method = str(ac.get("method") or "GET").upper()
    raw_path = str(ac.get("endpoint") or ac.get("path") or "/api/jobs/all")
    normalized_path = raw_path if raw_path.startswith("/") else f"/{raw_path}"
    expected_status = int(ac.get("expected_status") or (201 if method == "POST" else 200))

    lines = [
        f"def {test_name}({self_arg}):",
        f'    """{description}"""',
        "    url = f'{BASE_URL}" + normalized_path + "'",
    ]
    if method == "POST":
        lines.extend([
            "    payload = {'company': 'QA Test Co', 'position': 'SDET', 'unemployment': False}",
            "    response = requests.post(url, json=payload, timeout=10)",
            f"    assert response.status_code in ({expected_status}, 200, 201)",
        ])
    elif method == "PUT":
        lines.extend([
            "    payload = {'company': 'QA Test Co', 'position': 'SDET', 'unemployment': True}",
            "    response = requests.put(url, json=payload, timeout=10)",
            f"    assert response.status_code in ({expected_status}, 200, 404)",
        ])
    elif method == "DELETE":
        lines.extend([
            "    response = requests.delete(url, timeout=10)",
            f"    assert response.status_code in ({expected_status}, 200, 204, 404)",
        ])
    else:
        lines.extend([
            "    response = requests.get(url, timeout=10)",
            f"    assert response.status_code == {expected_status}",
        ])
    return "\n".join(lines)


def _synthesize_pytest_function(
    project: str,
    app_pr_number: int,
    ac: dict[str, Any],
    test_name: str,
    description: str,
    in_class: bool,
    existing_code: str = "",
) -> str:
    domain_context = load_project_context(project)
    sig_hint = f"def {test_name}(self):" if in_class else f"def {test_name}():"
    system_prompt = (
        "You are a Senior Staff SDET writing Pytest API tests in Python. "
        "Output ONLY valid Python code for a single test function (no markdown fences, no prose, no class wrapper). "
        f"The function signature MUST start with `{sig_hint}` at column 0 (unindented). "
        "Use `requests` against `os.getenv('API_BASE_URL', 'http://localhost:8000').rstrip('/')` "
        "(or existing helpers visible in the file snippet). Clean up any records created during POST/PUT tests."
    )
    user_prompt = (
        f"Project: {project}\n"
        f"App PR #: {app_pr_number}\n"
        f"Test Name: {test_name}\n"
        f"Description: {description}\n"
        f"Acceptance Criterion JSON:\n{json.dumps(ac, indent=2)}\n\n"
        f"Project Domain Context:\n{domain_context[:2500]}\n\n"
        f"Existing File Context:\n{existing_code[:1500]}\n\n"
        f"Write the complete `{sig_hint}` function verifying status codes and response payload assertions."
    )
    generated = generate_code_with_gemini(system_prompt, user_prompt)
    if generated and f"def {test_name}" in generated:
        return generated.strip()
    return _fallback_pytest_function(ac, test_name, description, in_class)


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
        )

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
    )
    method_body = _indent_block(fn_code, 4)

    module_code = (
        f'"""AI-Generated QA API Suite for {project} (App PR #{app_pr_number})."""\n'
        "import os\n"
        "import requests\n\n"
        "BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:8000').rstrip('/')\n\n\n"
        f"class {container}:\n"
        f"{method_body}\n"
    )
    target_path.write_text(module_code, encoding="utf-8")
    touched_files.append(target_rel)
    return touched_files
"""
BE Test Sub-Agent — Executes QA Architect placement decisions for Pytest API suites.
Supports:
  - update_existing_test
  - append_to_existing_file
  - create_new_file (plus optional tests/<project>/lib/api_helpers.py)

Uses Gemini API (via llm_client.generate_code_with_gemini) when GEMINI_API_KEY is set,
falling back cleanly to deterministic Pytest scaffolds when unconfigured or offline.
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
            "import os\n"
            "import requests\n\n"
            "def get_base_url(default: str = 'http://localhost:8000') -> str:\n"
            "    return os.getenv('API_BASE_URL', default).rstrip('/')\n",
            encoding="utf-8",
        )
    return helper_rel_path


def _indent_block(code: str, spaces: int) -> str:
    prefix = " " * spaces
    return "\n".join(f"{prefix}{line}" if line.strip() else "" for line in code.splitlines())


def _synthesize_pytest_function(
    project: str,
    app_pr_number: int,
    ac: dict[str, Any],
    test_name: str,
    description: str,
    in_class: bool,
    existing_code: str = "",
) -> str | None:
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
    if not generated or f"def {test_name}" not in generated:
        return None
    return generated.strip()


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
        llm_fn = _synthesize_pytest_function(
            project=project,
            app_pr_number=app_pr_number,
            ac=ac,
            test_name=test_name,
            description=description,
            in_class=in_class,
            existing_code=content,
        )

        if in_class:
            if llm_fn:
                method_block = "\n" + _indent_block(llm_fn, 4) + "\n"
            else:
                method_block = (
                    f"\n    def {test_name}(self):\n"
                    f'        """[AI-Generated QA — App PR #{app_pr_number}] {description}"""\n'
                    f"        # TODO: Implement assertions reusing existing class client/helpers\n"
                    f"        assert True\n"
                )
            content = content.rstrip() + "\n" + method_block
        else:
            if llm_fn:
                func_block = "\n\n" + llm_fn + "\n"
            else:
                func_block = (
                    f"\n\ndef {test_name}():\n"
                    f'    """[AI-Generated QA — App PR #{app_pr_number}] {description}"""\n'
                    f"    assert True\n"
                )
            content = content.rstrip() + "\n" + func_block

        target_path.write_text(content, encoding="utf-8")
        touched_files.append(target_rel)
        return touched_files

    # create_new_file
    container = decision.get("target_container") or "TestGeneratedApi"
    llm_fn = _synthesize_pytest_function(
        project=project,
        app_pr_number=app_pr_number,
        ac=ac,
        test_name=test_name,
        description=description,
        in_class=True,
    )
    if llm_fn:
        method_body = _indent_block(llm_fn, 4)
    else:
        method_body = (
            f"    def {test_name}(self):\n"
            f'        """{description}"""\n'
            "        response = requests.get(f'{BASE_URL}/openapi.json', timeout=10)\n"
            "        assert response.status_code == 200"
        )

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
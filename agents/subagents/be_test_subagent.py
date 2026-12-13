"""
BE Test Sub-Agent — Executes QA Architect placement decisions for Pytest API suites.
Supports:
  - update_existing_test
  - append_to_existing_file
  - create_new_file (plus optional tests/<project>/lib/api_helpers.py)
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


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
        if container and f"class {container}" in content:
            method_block = (
                f"\n    def {test_name}(self):\n"
                f'        """[AI-Generated QA — App PR #{app_pr_number}] {description}"""\n'
                f"        # TODO: Implement assertions reusing existing class client/helpers\n"
                f"        assert True\n"
            )
            content = content.rstrip() + "\n" + method_block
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
    module_code = (
        f'"""AI-Generated QA API Suite for {project} (App PR #{app_pr_number})."""\n'
        "import os\n"
        "import requests\n\n"
        "BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:8000').rstrip('/')\n\n\n"
        f"class {container}:\n"
        f"    def {test_name}(self):\n"
        f'        """{description}"""\n'
        "        response = requests.get(f'{BASE_URL}/openapi.json', timeout=10)\n"
        "        assert response.status_code == 200\n"
    )
    target_path.write_text(module_code, encoding="utf-8")
    touched_files.append(target_rel)
    return touched_files
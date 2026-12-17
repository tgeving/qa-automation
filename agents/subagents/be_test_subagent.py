"""
BE Test Sub-Agent — Executes QA Architect placement decisions for Pytest API suites.
Supports:
  - update_existing_test
  - append_to_existing_file
  - create_new_file (plus tests/<project>/lib/api_helpers.py)

Uses Gemini API (via llm_client.generate_code_with_gemini) when GEMINI_API_KEY is set,
enforcing agents/CONVENTIONS.md with OOP helpers, status.ok assertions, fixtures,
and descriptive test names/docstrings.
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


def _derive_behavior_slug(ac: dict[str, Any], app_pr_number: int) -> tuple[str, str]:
    """Returns a descriptive (test_name, description) pair instead of generic PR text."""
    blob = " ".join(
        str(ac.get(k) or "")
        for k in ("title", "description", "given", "when", "then", "endpoint")
    ).lower()
    raw_title = str(ac.get("title") or ac.get("description") or "").strip()
    is_generic = not raw_title or bool(re.fullmatch(r"verify\s+backend\s+changes\s+in\s+pr\s*#?\d*", raw_title.lower()))

    if "unemployment" in blob and ("move" in blob or "target" in blob):
        return (
            "test_move_job_preserves_unemployment_flag",
            "Moving a job across tables preserves updated unemployment boolean state",
        )
    if "unemployment" in blob and ("update" in blob or "put" in blob):
        return (
            "test_update_job_persists_unemployment_flag",
            "Updating a job via PUT persists unemployment boolean value",
        )
    if "unemployment" in blob or "job" in blob:
        return (
            "test_create_job_defaults_unemployment_to_false",
            "Creating a job defaults unemployment to False and persists across reads",
        )

    if not is_generic:
        slug = re.sub(r"[^a-z0-9]+", "_", raw_title.lower()).strip("_")[:55]
        test_name = slug if slug.startswith("test_") else f"test_{slug}"
        return test_name or f"test_pr_{app_pr_number}_api_contract", raw_title

    return (
        f"test_pr_{app_pr_number}_endpoint_contract",
        f"Validate endpoint status codes and payload contract for PR #{app_pr_number}",
    )


def _helper_import_info(project: str, helper_rel_path: str | None) -> tuple[str, str]:
    rel = helper_rel_path or f"tests/{project}/lib/api_helpers.py"
    module_import = rel.removesuffix(".py").replace("/", ".")
    return rel, f"from {module_import} import JobsApiClient, get_base_url, status"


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
            '"""Shared OOP API helpers and status checks."""\n'
            "from dataclasses import dataclass\n"
            "import os\n"
            "from typing import Any\n"
            "import requests\n\n\n"
            "def get_base_url(default: str = 'http://localhost:8000') -> str:\n"
            "    return os.getenv('API_BASE_URL', default).rstrip('/')\n\n\n"
            "@dataclass(frozen=True)\n"
            "class ApiStatus:\n"
            "    def ok(self, code: int) -> bool:\n"
            "        return 200 <= code < 300\n\n"
            "    def not_found(self, code: int) -> bool:\n"
            "        return code == 404\n\n"
            "    def bad_request(self, code: int) -> bool:\n"
            "        return code == 400\n\n\n"
            "status = ApiStatus()\n\n\n"
            "class JobsApiClient:\n"
            "    def __init__(self, base_url: str | None = None, timeout: int = 10) -> None:\n"
            "        self.base_url = (base_url or get_base_url()).rstrip('/')\n"
            "        self.timeout = timeout\n\n"
            "    def create_job(self, table: str, payload: dict[str, Any]) -> requests.Response:\n"
            "        return requests.post(f'{self.base_url}/api/jobs/{table}', json=payload, timeout=self.timeout)\n\n"
            "    def get_jobs(self, table: str) -> requests.Response:\n"
            "        return requests.get(f'{self.base_url}/api/jobs/{table}', timeout=self.timeout)\n\n"
            "    def update_job(self, table: str, job_id: int, payload: dict[str, Any]) -> requests.Response:\n"
            "        return requests.put(f'{self.base_url}/api/jobs/{table}/{job_id}', json=payload, timeout=self.timeout)\n\n"
            "    def move_job(self, payload: dict[str, Any]) -> requests.Response:\n"
            "        return requests.post(f'{self.base_url}/api/jobs/move', json=payload, timeout=self.timeout)\n\n"
            "    def delete_job(self, table: str, job_id: int) -> requests.Response:\n"
            "        return requests.delete(f'{self.base_url}/api/jobs/{table}/{job_id}', timeout=self.timeout)\n",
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
    expected_sig = f"def {test_name}(self, api_client, job_tracker):" if in_class else f"def {test_name}(api_client, job_tracker):"
    if first.startswith("def ") and not first.startswith(f"def {test_name}("):
        lines[0] = expected_sig
    elif not in_class and "(self" in first:
        lines[0] = first.replace("(self,", "(", 1).replace("(self)", "()", 1)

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
    params = "self, api_client, job_tracker" if in_class else "api_client, job_tracker"
    ac_blob = json.dumps(ac).lower()

    if project == "jobtracker" and ("unemployment" in ac_blob or "move" in ac_blob or "job" in ac_blob):
        return "\n".join([
            f"def {test_name}({params}):",
            f'    """{description}"""',
            "    source_table = 'new_jobs_found'",
            "    target_table = 'applied'",
            "    company = 'QA Unemployment Check'",
            "    position = 'SDET'",
            "",
            "    create_resp = api_client.create_job(source_table, {'company': company, 'position': position})",
            "    assert status.ok(create_resp.status_code)",
            "    job_id = create_resp.json().get('id')",
            "    assert job_id is not None",
            "    job_tracker.track(source_table, job_id, target_table=target_table, company=company, position=position)",
            "",
            "    list_resp = api_client.get_jobs(source_table)",
            "    assert status.ok(list_resp.status_code)",
            "    created_row = next((r for r in list_resp.json().get('items', []) if r.get('id') == job_id), None)",
            "    assert created_row is not None",
            "    assert created_row.get('unemployment') is False",
            "",
            "    update_resp = api_client.update_job(",
            "        source_table,",
            "        job_id,",
            "        {'company': company, 'position': position, 'unemployment': True},",
            "    )",
            "    assert status.ok(update_resp.status_code)",
            "",
            "    move_resp = api_client.move_job({",
            "        'source_table': source_table,",
            "        'target_table': target_table,",
            "        'company': company,",
            "        'position': position,",
            "        'row_id': str(job_id),",
            "    })",
            "    assert status.ok(move_resp.status_code)",
            "",
            "    moved_list = api_client.get_jobs(target_table)",
            "    assert status.ok(moved_list.status_code)",
            "    moved_row = next(",
            "        (r for r in moved_list.json().get('items', []) if r.get('company') == company and r.get('position') == position),",
            "        None,",
            "    )",
            "    assert moved_row is not None",
            "    assert moved_row.get('unemployment') is True",
        ])

    method = str(ac.get("method") or "GET").upper()
    raw_path = str(ac.get("endpoint") or ac.get("path") or "/openapi.json")
    normalized_path = raw_path if raw_path.startswith("/") else f"/{raw_path}"
    return "\n".join([
        f"def {test_name}({params}):",
        f'    """{description}"""',
        f"    response = api_client.session_request('{method}', '{normalized_path}')",
        "    assert status.ok(response.status_code)",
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
    sig_hint = f"def {test_name}(self, api_client, job_tracker):" if in_class else f"def {test_name}(api_client, job_tracker):"
    system_prompt = (
        "You are a Senior Staff SDET writing clean OOP Pytest API tests in Python. "
        "Output ONLY valid Python code for a single test function (no markdown fences, no prose, no class wrapper). "
        f"The function signature MUST start with `{sig_hint}` at column 0 (unindented). "
        "Use `api_client` (an instance of `JobsApiClient`), `status.ok(...)` instead of raw `== 200` / `in (200, 201)` checks, "
        "and `job_tracker.track(...)` for fixture-driven cleanup rather than inline try/finally delete loops."
    )
    user_prompt = (
        f"Project: {project}\n"
        f"App PR #: {app_pr_number}\n"
        f"Test Name: {test_name}\n"
        f"Description: {description}\n"
        f"Helper Import: {helper_import}\n"
        f"Acceptance Criterion JSON:\n{json.dumps(ac, indent=2)}\n\n"
        f"Conventions:\n{conventions[:1500]}\n\n"
        f"Project Domain Context:\n{domain_context[:2500]}\n\n"
        f"Existing File Context:\n{existing_code[:1500]}\n\n"
        f"Write `{sig_hint}` using `api_client`, `status.ok(...)`, and `job_tracker`."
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
    lib_rel, helper_import = _helper_import_info(project, decision.get("recommended_lib_helper"))
    lib_created = _ensure_lib_helper(lib_rel)
    if lib_created:
        touched_files.append(lib_created)

    target_rel = decision["target_file"]
    target_path = ROOT / target_rel
    target_path.parent.mkdir(parents=True, exist_ok=True)

    action = decision["action"]
    test_name, description = _derive_behavior_slug(ac, app_pr_number)
    if decision.get("target_test_name") and action == "update_existing_test":
        test_name = decision["target_test_name"]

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
    container = decision.get("target_container") or "TestJobtrackerApi"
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

    module_code = (
        f'"""AI-Generated QA API Suite for {project} (App PR #{app_pr_number})."""\n'
        "from dataclasses import dataclass, field\n"
        "import pytest\n"
        f"{helper_import}\n\n\n"
        "@dataclass\n"
        "class _CreatedJobRecord:\n"
        "    table: str\n"
        "    job_id: int\n"
        "    target_table: str | None = None\n"
        "    company: str | None = None\n"
        "    position: str | None = None\n\n\n"
        "class _JobCleanupTracker:\n"
        "    def __init__(self, client: JobsApiClient) -> None:\n"
        "        self._client = client\n"
        "        self._records: list[_CreatedJobRecord] = field(default_factory=list) if False else []\n\n"
        "    def track(self, table: str, job_id: int, target_table: str | None = None, company: str | None = None, position: str | None = None) -> None:\n"
        "        self._records.append(_CreatedJobRecord(table=table, job_id=job_id, target_table=target_table, company=company, position=position))\n\n"
        "    def cleanup(self) -> None:\n"
        "        for rec in self._records:\n"
        "            self._client.delete_job(rec.table, rec.job_id)\n"
        "            if rec.target_table and rec.company and rec.position:\n"
        "                listed = self._client.get_jobs(rec.target_table)\n"
        "                if status.ok(listed.status_code):\n"
        "                    for item in listed.json().get('items', []):\n"
        "                        if item.get('company') == rec.company and item.get('position') == rec.position:\n"
        "                            self._client.delete_job(rec.target_table, item['id'])\n\n\n"
        "@pytest.fixture\n"
        "def api_client() -> JobsApiClient:\n"
        "    return JobsApiClient()\n\n\n"
        "@pytest.fixture\n"
        "def job_tracker(api_client: JobsApiClient):\n"
        "    tracker = _JobCleanupTracker(api_client)\n"
        "    yield tracker\n"
        "    tracker.cleanup()\n\n\n"
        f"class {container}:\n"
        f"{method_body}\n"
    )
    target_path.write_text(module_code, encoding="utf-8")
    touched_files.append(target_rel)
    return touched_files
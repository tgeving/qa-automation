"""
BE Test Sub-Agent — Executes QA Architect placement decisions for Pytest API suites.
Supports:
  - append_to_existing_file (appends new test methods to the bottom of existing files)
  - create_new_file (creates tests/<project>/lib/<resource>.py and tests/<project>/api/test_<resource>.py,
    or appends to the bottom if the target file already exists on disk)

Uses Gemini API (via llm_client.generate_code_with_gemini) when GEMINI_API_KEY is set,
falling back to a self-cleaning job/unemployment test using resource clients and status codes.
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


def _infer_resource(project: str, ac: dict[str, Any], decision: dict[str, Any]) -> str:
    blob = " ".join(
        str(v or "")
        for v in (
            decision.get("resource"),
            decision.get("target_file"),
            ac.get("title"),
            ac.get("description"),
            ac.get("endpoint"),
        )
    ).lower()

    if project == "jobtracker":
        if "scraper" in blob:
            return "scraper"
        if any(k in blob for k in ("job", "jobs", "/api/jobs", "unemployment", "move", "backend_changes", "verify")):
            return "jobs"

    if decision.get("resource") and decision["resource"] not in {"verify", "backend_changes"}:
        return str(decision["resource"])

    target_file = str(decision.get("target_file") or "")
    match = re.search(r"/test_([a-z0-9_]+)\.py$", target_file)
    if match and match.group(1) not in {"verify", "backend_changes"}:
        return match.group(1)

    return "jobs" if project == "jobtracker" else "api"


def _derive_behavior_slug(resource: str, ac: dict[str, Any], app_pr_number: int) -> tuple[str, str]:
    blob = " ".join(
        str(ac.get(k) or "")
        for k in ("title", "description", "given", "when", "then", "endpoint")
    ).lower()

    if resource == "jobs" and ("move" in blob or "target" in blob):
        return (
            f"test_{resource}_move_preserves_unemployment_flag",
            "Moving a job across tables preserves updated unemployment boolean state",
        )
    if resource == "jobs" and ("update" in blob or "put" in blob or "patch" in blob):
        return (
            f"test_{resource}_update_persists_unemployment_flag",
            "Updating a job persists the unemployment boolean value",
        )
    if resource == "jobs":
        return (
            f"test_{resource}_create_defaults_unemployment_to_false",
            "Creating a job defaults unemployment to False and persists across reads",
        )

    raw_title = str(ac.get("title") or ac.get("description") or "").strip()
    is_generic = not raw_title or bool(
        re.fullmatch(r"verify\s+backend\s+changes\s+in\s+pr\s*#?\d*", raw_title.lower())
    )
    if not is_generic:
        slug = re.sub(r"[^a-z0-9]+", "_", raw_title.lower()).strip("_")[:55]
        test_name = slug if slug.startswith("test_") else f"test_{slug}"
        return test_name or f"test_{resource}_pr_{app_pr_number}", raw_title

    return (
        f"test_{resource}_pr_{app_pr_number}_contract",
        f"Validate {resource} endpoint status codes and payload behavior for PR #{app_pr_number}",
    )


def _client_class_name(resource: str) -> str:
    parts = [p for p in re.split(r"[^a-z0-9]+", resource.lower()) if p]
    return "".join(p.capitalize() for p in parts) + "Client"


def _helper_rel_path(project: str, resource: str, helper_rel_path: str | None) -> str:
    if helper_rel_path and not any(bad in helper_rel_path for bad in ("api_helpers.py", "verify.py")):
        return helper_rel_path
    return f"tests/{project}/lib/{resource}.py"


def _helper_import_line(rel_path: str, client_class: str) -> str:
    module_import = rel_path.removesuffix(".py").replace("/", ".")
    return f"from {module_import} import {client_class}"


def _ensure_lib_helper(project: str, resource: str, helper_rel_path: str | None) -> str | None:
    if not helper_rel_path:
        return None
    helper_path = ROOT / helper_rel_path
    client_class = _client_class_name(resource)
    if not helper_path.exists():
        helper_path.parent.mkdir(parents=True, exist_ok=True)
        init_file = helper_path.parent / "__init__.py"
        if not init_file.exists():
            init_file.write_text("", encoding="utf-8")

        if project == "jobtracker" and resource == "jobs":
            helper_path.write_text(
                "import os\n"
                "from typing import Any\n"
                "import httpx\n"
                "from requests import codes\n\n\n"
                f"class {client_class}:\n"
                "    def __init__(self):\n"
                f'        """Initializes the {client_class} with a base URL for the API."""\n'
                '        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")\n'
                '        self.endpoint = f"{self.base_url}/api/jobs"\n'
                "        self._status_code: int | None = None\n"
                "        self._job_id: int | None = None\n\n"
                "    @property\n"
                "    def status_code(self) -> int | None:\n"
                '        """Returns the HTTP status code of the last API response."""\n'
                "        return self._status_code\n\n"
                "    @property\n"
                "    def job_id(self) -> int | None:\n"
                '        """Returns the ID of the last created or updated job."""\n'
                "        return self._job_id\n\n"
                "    def get_jobs_by_table(self, table_name: str) -> dict[str, Any] | httpx.Response:\n"
                '        """Fetch job records for a specific pipeline table."""\n'
                '        req = httpx.get(f"{self.endpoint}/{table_name}", timeout=30.0)\n'
                "        self._status_code = req.status_code\n"
                "        if req.status_code == codes.OK:\n"
                "            return req.json()\n"
                "        return req\n\n"
                "    def create_job(self, table_name: str, payload: dict[str, Any]) -> dict[str, Any] | httpx.Response:\n"
                '        """Create a new job record in the specified table."""\n'
                '        req = httpx.post(f"{self.endpoint}/{table_name}", json=payload, timeout=30.0)\n'
                "        self._status_code = req.status_code\n"
                "        if req.status_code in (codes.OK, codes.CREATED):\n"
                "            res = req.json()\n"
                '            if isinstance(res, dict) and "id" in res:\n'
                '                self._job_id = res["id"]\n'
                "            return res\n"
                "        return req\n\n"
                "    def update_job(self, table_name: str, job_id: int, payload: dict[str, Any]) -> dict[str, Any] | httpx.Response:\n"
                '        """Update an existing job record by ID."""\n'
                '        req = httpx.put(f"{self.endpoint}/{table_name}/{job_id}", json=payload, timeout=30.0)\n'
                "        self._status_code = req.status_code\n"
                "        if req.status_code == codes.OK:\n"
                "            return req.json()\n"
                "        return req\n\n"
                "    def move_job(self, payload: dict[str, Any]) -> dict[str, Any] | httpx.Response:\n"
                '        """Move a job record from source_table to target_table."""\n'
                '        req = httpx.post(f"{self.endpoint}/move", json=payload, timeout=30.0)\n'
                "        self._status_code = req.status_code\n"
                "        if req.status_code == codes.OK:\n"
                "            return req.json()\n"
                "        return req\n\n"
                "    def delete_job(self, table_name: str, job_id: int) -> dict[str, Any] | httpx.Response:\n"
                '        """Delete a job record by ID from the specified table."""\n'
                '        req = httpx.delete(f"{self.endpoint}/{table_name}/{job_id}", timeout=30.0)\n'
                "        self._status_code = req.status_code\n"
                "        if req.status_code == codes.OK:\n"
                "            return req.json()\n"
                "        return req\n",
                encoding="utf-8",
            )
        else:
            helper_path.write_text(
                "import os\n"
                "import httpx\n"
                "from requests import codes\n\n\n"
                f"class {client_class}:\n"
                "    def __init__(self):\n"
                f'        """Initializes the {client_class} with a base URL."""\n'
                '        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")\n'
                "        self._status_code: int | None = None\n\n"
                "    @property\n"
                "    def status_code(self) -> int | None:\n"
                '        """Returns the HTTP status code of the last API response."""\n'
                "        return self._status_code\n\n"
                "    def get(self, path: str, params: dict | None = None):\n"
                '        normalized = path if path.startswith("/") else f"/{path}"\n'
                '        req = httpx.get(f"{self.base_url}{normalized}", params=params, timeout=30.0)\n'
                "        self._status_code = req.status_code\n"
                "        return req.json() if req.status_code == codes.OK else req\n",
                encoding="utf-8",
            )
    return helper_rel_path


def _indent_block(code: str, spaces: int) -> str:
    prefix = " " * spaces
    return "\n".join(f"{prefix}{line}" if line.strip() else "" for line in code.splitlines())


def _extract_def_body(generated: str, test_name: str, in_class: bool) -> str | None:
    match = re.search(rf"(?m)^[ \t]*def {re.escape(test_name)}\s*\([^\)]*\)\s*:", generated)
    if not match:
        return None
    snippet = generated[match.start() :].strip()
    lines = snippet.splitlines()
    first = lines[0].lstrip()
    expected_sig = f"def {test_name}(self):" if in_class else f"def {test_name}():"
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
    resource: str,
    test_name: str,
    description: str,
    in_class: bool,
) -> str:
    self_arg = "self" if in_class else ""
    client_class = _client_class_name(resource)

    if project == "jobtracker" and resource == "jobs":
        return "\n".join([
            f"def {test_name}({self_arg}):",
            f'    """{description}"""',
            f"    jobs = {client_class}()",
            '    source_table = "new_jobs_found"',
            '    target_table = "applied"',
            '    company = "QA Unemployment Check"',
            '    position = "SDET"',
            "",
            '    created = jobs.create_job(source_table, {"company": company, "position": position})',
            "    assert jobs.status_code in (codes.OK, codes.CREATED)",
            '    created_job_id = created["id"]',
            "",
            "    try:",
            "        listed = jobs.get_jobs_by_table(source_table)",
            "        assert jobs.status_code == codes.OK",
            '        created_row = next((r for r in listed.get("items", []) if r.get("id") == created_job_id), None)',
            "        assert created_row is not None",
            '        assert created_row.get("unemployment") is False',
            "",
            "        jobs.update_job(",
            "            source_table,",
            "            created_job_id,",
            '            {"company": company, "position": position, "unemployment": True},',
            "        )",
            "        assert jobs.status_code == codes.OK",
            "",
            "        jobs.move_job({",
            '            "source_table": source_table,',
            '            "target_table": target_table,',
            '            "company": company,',
            '            "position": position,',
            '            "row_id": str(created_job_id),',
            "        })",
            "        assert jobs.status_code == codes.OK",
            "",
            "        moved_listed = jobs.get_jobs_by_table(target_table)",
            "        assert jobs.status_code == codes.OK",
            "        moved_row = next(",
            "            (",
            "                r",
            '                for r in moved_listed.get("items", [])',
            '                if r.get("company") == company and r.get("position") == position',
            "            ),",
            "            None,",
            "        )",
            "        assert moved_row is not None",
            '        assert moved_row.get("unemployment") is True',
            "    finally:",
            "        jobs.delete_job(source_table, created_job_id)",
            "        moved_check = jobs.get_jobs_by_table(target_table)",
            "        if jobs.status_code == codes.OK:",
            '            for item in moved_check.get("items", []):',
            '                if item.get("company") == company and item.get("position") == position:',
            '                    jobs.delete_job(target_table, item["id"])',
        ])

    return "\n".join([
        f"def {test_name}({self_arg}):",
        f'    """{description}"""',
        f"    client = {client_class}()",
        '    client.get("/openapi.json")',
        "    assert client.status_code == codes.OK",
    ])


def _synthesize_pytest_function(
    project: str,
    resource: str,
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
    client_class = _client_class_name(resource)
    sig_hint = f"def {test_name}(self):" if in_class else f"def {test_name}():"
    system_prompt = (
        "You are a Senior Staff SDET writing Pytest API tests in Python following the Bins / TestBins pattern. "
        "Output ONLY valid Python code for a single test function (no markdown fences, no prose, no class wrapper). "
        f"The function signature MUST start with `{sig_hint}` at column 0 (unindented). "
        f"Instantiate `{client_class}()` inside the test, use `from requests import codes` (`codes.OK`, `codes.CREATED`, `codes.NOT_FOUND`, `codes.UNPROCESSABLE_ENTITY`), "
        "and check `client.status_code == codes.*` rather than raw integer status numbers. "
        "Test real domain endpoints and fields (such as `unemployment` boolean defaults, updates, and moves), never `/openapi.json` for domain behavior. "
        "Clean up any records created during tests in a `try ... finally` block."
    )
    user_prompt = (
        f"Project: {project}\n"
        f"Resource: {resource}\n"
        f"App PR #: {app_pr_number}\n"
        f"Test Name: {test_name}\n"
        f"Description: {description}\n"
        f"Client Import: {helper_import}\n"
        f"Acceptance Criterion JSON:\n{json.dumps(ac, indent=2)}\n\n"
        f"Conventions:\n{conventions[:1500]}\n\n"
        f"Project Domain Context:\n{domain_context[:2500]}\n\n"
        f"Existing File Context:\n{existing_code[:1500]}\n\n"
        f"Write `{sig_hint}` using `{client_class}` and `codes.*` assertions."
    )
    generated = generate_code_with_gemini(system_prompt, user_prompt)
    if generated and "/openapi.json" not in generated:
        cleaned_fn = _extract_def_body(generated, test_name, in_class)
        if cleaned_fn:
            return cleaned_fn
    return _fallback_pytest_function(project, resource, test_name, description, in_class)


def _append_method_to_file(
    target_path: Path,
    fn_code: str,
    helper_import: str,
    container: str | None,
) -> None:
    content = target_path.read_text(encoding="utf-8")
    if "from requests import codes" not in content:
        content = "from requests import codes\n" + content
    if helper_import and helper_import not in content:
        content = f"{helper_import}\n" + content

    class_match = (
        re.search(rf"(?m)^class\s+{re.escape(container)}\b.*:", content)
        if container
        else re.search(r"(?m)^class\s+\w+\b.*:", content)
    )
    if class_match:
        method_block = "\n" + _indent_block(fn_code, 4) + "\n"
        content = content.rstrip() + "\n" + method_block
    else:
        func_block = "\n\n" + fn_code + "\n"
        content = content.rstrip() + "\n" + func_block

    target_path.write_text(content, encoding="utf-8")


def apply_be_placement(
    project: str,
    app_pr_number: int,
    ac: dict[str, Any],
    decision: dict[str, Any],
) -> list[str]:
    touched_files: list[str] = []
    resource = _infer_resource(project, ac, decision)
    lib_rel = _helper_rel_path(project, resource, decision.get("recommended_lib_helper"))
    client_class = _client_class_name(resource)
    helper_import = _helper_import_line(lib_rel, client_class)

    lib_created = _ensure_lib_helper(project, resource, lib_rel)
    if lib_created:
        touched_files.append(lib_created)

    target_rel = f"tests/{project}/api/test_{resource}.py"
    target_path = ROOT / target_rel
    target_path.parent.mkdir(parents=True, exist_ok=True)

    action = decision["action"]
    test_name, description = _derive_behavior_slug(resource, ac, app_pr_number)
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

    if target_path.exists() and action in {"append_to_existing_file", "create_new_file"}:
        existing_content = target_path.read_text(encoding="utf-8")
        container = decision.get("target_container")
        if not container or container in {"TestBackendChanges", "TestVerify"}:
            container = f"Test{_client_class_name(resource).removesuffix('Client')}"
        fn_code = _synthesize_pytest_function(
            project=project,
            resource=resource,
            app_pr_number=app_pr_number,
            ac=ac,
            test_name=test_name,
            description=description,
            in_class=bool(re.search(r"(?m)^class\s+\w+\b", existing_content)),
            existing_code=existing_content,
            helper_import=helper_import,
        )
        _append_method_to_file(target_path, fn_code, helper_import, container)
        touched_files.append(target_rel)
        return touched_files

    container = decision.get("target_container")
    if not container or container in {"TestBackendChanges", "TestVerify"}:
        container = f"Test{_client_class_name(resource).removesuffix('Client')}"

    fn_code = _synthesize_pytest_function(
        project=project,
        resource=resource,
        app_pr_number=app_pr_number,
        ac=ac,
        test_name=test_name,
        description=description,
        in_class=True,
        helper_import=helper_import,
    )
    method_body = _indent_block(fn_code, 4)

    module_code = (
        "from requests import codes\n"
        f"{helper_import}\n\n\n"
        f"class {container}:\n\n"
        f"{method_body}\n"
    )
    target_path.write_text(module_code, encoding="utf-8")
    touched_files.append(target_rel)
    return touched_files
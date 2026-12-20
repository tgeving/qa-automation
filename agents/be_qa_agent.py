import argparse
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import textwrap
import urllib.error
import urllib.request


API_LIB_REL = Path("tests") / "jobtracker" / "api" / "lib"


def load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'").strip()
        if key and key not in os.environ:
            os.environ[key] = val


def get_openapi_paths(openapi_url: str) -> list[str]:
    if not openapi_url:
        return []
    try:
        with urllib.request.urlopen(openapi_url, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            paths = data.get("paths", {})
            return sorted(paths.keys()) if isinstance(paths, dict) else []
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return []


def collect_files_snapshot(
    root: Path,
    max_files: int = 12,
    max_chars_per_file: int = 12000,
    max_total_chars: int = 45000,
    include_exts: tuple[str, ...] = (".py", ".sql", ".md", ".json", ".ts"),
) -> str:
    if not root.exists():
        return f"(Directory not found: {root})"

    skip_dirs = {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        ".pytest_cache",
    }
    chunks: list[str] = []
    total_chars = 0
    file_count = 0

    for path in sorted(root.rglob("*")):
        if file_count >= max_files or total_chars >= max_total_chars:
            break
        if any(part in skip_dirs for part in path.parts):
            continue
        if not path.is_file() or path.suffix.lower() not in include_exts:
            continue

        rel = path.relative_to(root)
        content = path.read_text(encoding="utf-8", errors="ignore")
        per_file_cap = 20000 if path.name == "server.py" else max_chars_per_file
        if len(content) > per_file_cap:
            content = content[:per_file_cap] + "\n... (truncated)"

        block = f"### File: `{rel}`\n```\n{content}\n```\n"
        if total_chars + len(block) > max_total_chars:
            remaining = max_total_chars - total_chars
            if remaining > 200:
                chunks.append(block[:remaining] + "\n... (snapshot capped)")
            break

        chunks.append(block)
        total_chars += len(block)
        file_count += 1

    return "\n".join(chunks) if chunks else "(No matching files found)"


def read_optional_file(path: Path) -> str:
    if not path.exists():
        return f"(Not found: {path})"
    return path.read_text(encoding="utf-8", errors="ignore")


def target_file_stem(target_file: Path) -> str:
    """Return the normalized resource stem for a test file (e.g., test_jobs.py -> jobs)."""
    stem = target_file.stem.lower()
    if stem.startswith("test_"):
        stem = stem[len("test_") :]
    stem = re.sub(r"[^a-z0-9]+", "_", stem).strip("_")
    return stem or "tests"


def derive_test_class_name(target_file: Path) -> str:
    """Return Test<Filename> from a target test file (e.g., test_jobs.py -> TestJobs)."""
    stem = target_file_stem(target_file)
    pascal = "".join(part.capitalize() for part in stem.split("_") if part)
    return f"Test{pascal or 'Tests'}"


def _slugify_snake(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    return re.sub(r"_+", "_", cleaned)


def infer_method_name_from_body(body_src: str) -> str:
    """Best-effort inference of the API library method called inside a test body."""
    match = re.search(
        r"\b(?:jobs|jobs_client|client|buckets|api_client)\.([a-zA-Z_][a-zA-Z0-9_]*)\s*\(",
        body_src,
    )
    if match:
        return match.group(1)
    return "api"


def normalize_test_method_name(raw_name: str, body_src: str, file_stem: str) -> str:
    """Normalize a test name to `test_<filename>_<Method>_<name_of_test>`."""
    suffix = raw_name[5:] if raw_name.startswith("test_") else raw_name
    suffix = _slugify_snake(suffix)

    prefix_stem = f"{file_stem}_"
    if suffix.startswith(prefix_stem):
        suffix = suffix[len(prefix_stem) :]

    inferred_method = _slugify_snake(infer_method_name_from_body(body_src))
    known_methods = (
        "get_jobs_by_table",
        "get_all_jobs",
        "create_job",
        "update_job",
        "delete_job",
        "bulk_delete_jobs",
        "move_job",
        "get_buckets",
    )
    matched_method = next((m for m in known_methods if suffix.startswith(f"{m}_") or suffix == m), "")

    if matched_method:
        rest = suffix[len(matched_method) :].strip("_")
        method_part = matched_method
    else:
        rest = suffix
        method_part = inferred_method

    parts = ["test", file_stem]
    if method_part and method_part != "api":
        parts.append(method_part)
    if rest:
        parts.append(rest)
    return re.sub(r"_+", "_", "_".join(parts))


def load_api_lib_sources(qa_repo: Path) -> tuple[str, dict[str, set[str]], list[str]]:
    """Scan all library files in tests/jobtracker/api/lib.

    Returns:
        (markdown_snapshot, methods_by_file, import_hints)
    """
    lib_dir = qa_repo / API_LIB_REL
    if not lib_dir.exists():
        return f"({API_LIB_REL.as_posix()} not found)", {}, []

    chunks: list[str] = []
    methods_by_file: dict[str, set[str]] = {}
    import_hints: list[str] = []

    for py_file in sorted(lib_dir.glob("*.py")):
        if py_file.name == "__init__.py":
            continue
        source = py_file.read_text(encoding="utf-8", errors="ignore")
        rel = py_file.relative_to(qa_repo).as_posix()
        module_path = rel[:-3].replace("/", ".")
        methods: set[str] = set()

        try:
            tree = ast.parse(source)
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    init_sig = "()"
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef):
                            if item.name == "__init__":
                                args = [a.arg for a in item.args.args if a.arg != "self"]
                                init_sig = f"({', '.join(args)})"
                            elif not item.name.startswith("__"):
                                methods.add(item.name)
                    import_hints.append(
                        f"- `from {module_path} import {node.name}`  (constructor: `{node.name}{init_sig}`)"
                    )
                elif isinstance(node, ast.FunctionDef) and not node.name.startswith("__"):
                    methods.add(node.name)
        except SyntaxError:
            pass

        methods_by_file[rel] = methods
        capped = source if len(source) <= 6000 else source[:6000] + "\n... (truncated)"
        chunks.append(f"### Existing Library: `{rel}`\n```python\n{capped}\n```")

    if not chunks:
        return f"(No .py library files found in {API_LIB_REL.as_posix()})", {}, []
    return "\n\n".join(chunks), methods_by_file, import_hints


def resolve_authoritative_import(qa_repo: Path, target_file: Path) -> str:
    """Resolve the exact library import line from the existing test file or api/lib."""
    if target_file.exists():
        existing_src = target_file.read_text(encoding="utf-8", errors="ignore")
        match = re.search(
            r"^(?:from\s+tests\.jobtracker(?:\.api)?\.lib\.[A-Za-z0-9_]+\s+import\s+[A-Za-z0-9_,\s]+|import\s+tests\.jobtracker(?:\.api)?\.lib\.[A-Za-z0-9_]+)",
            existing_src,
            flags=re.MULTILINE,
        )
        if match:
            return match.group(0).strip()

    _, _, import_hints = load_api_lib_sources(qa_repo)
    for hint in import_hints:
        m = re.search(r"`(from\s+[^\s`]+\s+import\s+[^\s`]+)`", hint)
        if m:
            return m.group(1)

    return "from tests.jobtracker.api.lib.jobs import Jobs"


def _extract_defined_fixtures(conftest_path: Path) -> set[str]:
    if not conftest_path.exists():
        return set()
    try:
        tree = ast.parse(conftest_path.read_text(encoding="utf-8", errors="ignore"))
    except SyntaxError:
        return set()

    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if (
                    (isinstance(dec, ast.Attribute) and dec.attr == "fixture")
                    or (isinstance(dec, ast.Name) and dec.id == "fixture")
                    or (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Attribute)
                        and dec.func.attr == "fixture"
                    )
                ):
                    names.add(node.name)
                    break
    return names


def _merge_conftest_imports(source: str, required_imports: list[str]) -> str:
    lines = source.splitlines()
    existing_norm = {
        re.sub(r"\s+", " ", l.strip())
        for l in lines
        if l.strip().startswith(("import ", "from "))
    }
    missing = [
        imp
        for imp in required_imports
        if re.sub(r"\s+", " ", imp.strip()) not in existing_norm
    ]
    if not missing:
        return source if source.endswith("\n") else source + "\n"

    insert_at = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(("import ", "from ")):
            insert_at = idx + 1
    updated_lines = lines[:insert_at] + missing + lines[insert_at:]
    return "\n".join(updated_lines).rstrip() + "\n"


def _ensure_conftest_fixtures(
    conftest_path: Path,
    fixtures: dict[str, tuple[list[str], str]],
    dry_run: bool,
) -> tuple[bool, str]:
    """Create conftest_path if missing, or append only fixtures not already defined."""
    existing_fixtures = _extract_defined_fixtures(conftest_path)
    missing_items = [(name, spec) for name, spec in fixtures.items() if name not in existing_fixtures]

    if not conftest_path.exists():
        imports: list[str] = []
        blocks: list[str] = []
        for _, (imps, code) in missing_items:
            for imp in imps:
                if imp not in imports:
                    imports.append(imp)
            blocks.append(textwrap.dedent(code).strip())

        content = "\n".join(imports) + "\n\n\n" + "\n\n\n".join(blocks) + "\n"
        if dry_run:
            return True, f"[DRY-RUN] Would create {conftest_path} with fixtures: {', '.join(fixtures.keys())}."

        conftest_path.parent.mkdir(parents=True, exist_ok=True)
        conftest_path.write_text(content, encoding="utf-8")
        compile_res = subprocess.run(
            ["python", "-m", "py_compile", str(conftest_path)],
            capture_output=True,
            text=True,
        )
        if compile_res.returncode != 0:
            conftest_path.unlink(missing_ok=True)
            return False, f"py_compile failed; removed {conftest_path}:\n{compile_res.stderr}"
        return True, f"Created {conftest_path} with fixtures: {', '.join(fixtures.keys())}."

    if not missing_items:
        return True, f"Kept existing {conftest_path} (all required fixtures already present)."

    original = conftest_path.read_text(encoding="utf-8")
    needed_imports: list[str] = []
    blocks_to_add: list[str] = []
    for _, (imps, code) in missing_items:
        needed_imports.extend(imps)
        blocks_to_add.append(textwrap.dedent(code).strip())

    updated = _merge_conftest_imports(original, needed_imports)
    updated = updated.rstrip() + "\n\n\n" + "\n\n\n".join(blocks_to_add) + "\n"

    if dry_run:
        names = ", ".join(name for name, _ in missing_items)
        return True, f"[DRY-RUN] Would append fixtures to {conftest_path}: {names}."

    conftest_path.write_text(updated, encoding="utf-8")
    compile_res = subprocess.run(
        ["python", "-m", "py_compile", str(conftest_path)],
        capture_output=True,
        text=True,
    )
    if compile_res.returncode != 0:
        conftest_path.write_text(original, encoding="utf-8")
        return False, f"py_compile failed; rolled back {conftest_path}:\n{compile_res.stderr}"

    names = ", ".join(name for name, _ in missing_items)
    return True, f"Appended fixtures to {conftest_path}: {names}."


def ensure_conftest_hierarchy(
    qa_repo: Path,
    target_file: Path,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Ensure global tests/conftest.py has session and project api/conftest.py has api_base_url."""
    tests_root = qa_repo / "tests"
    global_conftest = tests_root / "conftest.py"

    rel_target = target_file.relative_to(qa_repo) if target_file.is_relative_to(qa_repo) else target_file
    parts = rel_target.parts
    if len(parts) >= 3 and parts[0] == "tests":
        project_api_dir = qa_repo / parts[0] / parts[1] / parts[2]
        project_name = parts[1].upper()
    else:
        project_api_dir = target_file.parent
        project_name = "API"

    project_conftest = project_api_dir / "conftest.py"
    messages: list[str] = []

    has_parent_session = False
    cur = project_api_dir.parent
    while cur == qa_repo or qa_repo in cur.parents:
        if "session" in _extract_defined_fixtures(cur / "conftest.py"):
            has_parent_session = True
            break
        if cur == qa_repo:
            break
        cur = cur.parent

    if not has_parent_session:
        global_fixtures = {
            "session": (
                ["from typing import Generator", "import pytest", "import requests"],
                """
                @pytest.fixture
                def session() -> Generator[requests.Session, None, None]:
                    \"\"\"Shared HTTP session fixture inherited across test suites.\"\"\"
                    with requests.Session() as http_session:
                        yield http_session
                """,
            )
        }
        ok, msg = _ensure_conftest_fixtures(global_conftest, global_fixtures, dry_run=dry_run)
        messages.append(msg)
        if not ok:
            return False, "\n".join(messages)

    env_var = f"{project_name}_API_URL" if project_name != "API" else "API_BASE_URL"
    project_fixtures = {
        "api_base_url": (
            ["import os", "import pytest"],
            f"""
            @pytest.fixture(scope="session")
            def api_base_url() -> str:
                \"\"\"Base URL for {project_name} API tests.\"\"\"
                return os.getenv("{env_var}", os.getenv("JOBTRACKER_API_URL", "http://localhost:8000")).rstrip("/")
            """,
        )
    }
    ok, msg = _ensure_conftest_fixtures(project_conftest, project_fixtures, dry_run=dry_run)
    messages.append(msg)
    if not ok:
        return False, "\n".join(messages)

    return True, "\n".join(messages)


def build_be_qa_prompt(
    repo: str,
    be_repo: Path,
    qa_repo: Path,
    tests_subdir: str,
    openapi_url: str,
    architect_doc_rel: str,
    authoritative_import: str,
    target_file: Path,
) -> str:
    openapi_paths = get_openapi_paths(openapi_url)
    master_doc = read_optional_file(qa_repo / "agents" / "prompts" / "qa_master.md")
    architect_doc = read_optional_file(qa_repo / architect_doc_rel)
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    inventory_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_inventory.json")
    placement_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_placement_plan.json")
    context_doc = read_optional_file(qa_repo / "agents" / "projects" / "jobtracker.md")
    lib_sources, _, import_hints = load_api_lib_sources(qa_repo)
    hints_text = "\n".join(import_hints) if import_hints else "(No classes detected)"
    file_stem = target_file_stem(target_file)
    class_name = derive_test_class_name(target_file)

    be_snapshot = collect_files_snapshot(
        be_repo,
        max_files=12,
        max_chars_per_file=12000,
        max_total_chars=45000,
    )
    qa_snapshot = collect_files_snapshot(
        qa_repo / tests_subdir,
        max_files=12,
        max_chars_per_file=6000,
        max_total_chars=25000,
    )

    parts = [
        "# Role: BE QA Agent (`jobtracker-backend`)\n\n",
        f"Audit FastAPI endpoints, OpenAPI paths, and DB behaviors for `{repo}` against `{tests_subdir}`.\n\n",
        f"Repository: {repo}\n",
        f"OpenAPI Paths Available: {openapi_paths}\n\n",
        "## Required Output Structure\n",
        "1. Coverage Matrix (Endpoint / Behavior | Existing Test | Missing Cases | Priority)\n",
        "2. Missing Test Specs (follow suite_placement_plan: update_existing | append | create_new_file)\n",
        "3. Testability Notes & Risks\n\n",
        "## Hard Convention Enforcement (Overrides Generic Pytest Habits)\n",
        "- Follow **QA Architect Agent** and **Repository Conventions (`agents/CONVENTIONS.md`)** verbatim.\n",
        f"- Use this EXACT import in test files: `{authoritative_import}`.\n",
        "- ALL API library methods in `tests/jobtracker/api/lib/*.py` MUST use `self.base_url` everywhere (NEVER `BASE_URL`), use `self.session.<verb>(...)`, and support BOTH explicit field keyword arguments AND an optional `payload: dict | None = None` dict (e.g., `def create_job(self, table_name: str, company: str = ..., ..., payload: dict | None = None)`), building/merging the request dict internally when `payload` is omitted.\n",
        '- In standard tests, prefer passing explicit field keyword arguments directly to library methods (e.g., `jobs_client.create_job(table_name="applied", company="Beta Corp", position="QA Engineer", date_applied="2026-03-01", wfh="Remote", notes="Test job creation", job_link="https://example.com/beta", unemployment=False)`), and use `payload={...}` only when testing malformed/custom raw payload shapes.\n',
        "- Do NOT annotate pytest fixture parameters like `session` with `Session`, `requests.Session`, or `Any` (use plain `session`).\n",
        "- Always use `@pytest.fixture` (NEVER bare `@fixture`).\n",
        "- Do NOT call unimported helper functions like `gen_company()` or `gen_job_title()`; use literal or unique test strings unless explicitly imported from an existing module in the snapshot.\n",
        "- Include ONLY imports that are actually used in the file; keep imports sorted and grouped.\n",
        "- Do NOT leave unused local variables inside any test method.\n",
        f"- Name the test class EXACTLY `{class_name}`.\n",
        f"- Name EVERY test method `test_{file_stem}_<Method>_<short_description>` (e.g., `test_{file_stem}_get_jobs_by_table_valid_bucket_returns_items`).\n",
        f"- ALL JobTracker API library classes/helpers live in `{API_LIB_REL.as_posix()}/`. NEVER create a `tests/jobtracker/lib/` folder.\n",
        "- If the target library file in `tests/jobtracker/api/lib/` exists, add/update missing methods in it; if it does not exist, create it.\n",
        "- Always use library class methods inside tests—NEVER hardcode endpoint strings like `f\"{BASE_URL}/api/jobs/...\"` in test methods.\n",
        "- Define AT MOST ONE module-level `@pytest.fixture` (`created_job`) with an explicit return type annotation and docstring stating what it returns/yields, and delete the created job in teardown.\n",
        "- Every `def test_...` class method MUST start with `self` and include a short one-line docstring describing what the test is validating.\n",
        "- Do NOT use `httpx`, `requests.Session()`, inline `import requests`, or `base_url = os.getenv(...)` inside a `def test_*` method.\n",
        "- Do NOT write meta or reasoning comments inside generated code (keep comments short and factual).\n",
        "- Always use UPPERCASE `requests.codes` constants (`codes.OK`, `codes.CREATED`, `codes.BAD_REQUEST`, `codes.UNPROCESSABLE_ENTITY`, `codes.NOT_FOUND`).\n",
        "- Never reference undefined globals (such as `VALID_TABLES` or `BASE_URL`).\n",
        '- Do NOT generate any live `POST /api/scraper/run` test.\n\n',
        "## Verified Library Imports & Constructors\n",
        hints_text,
        f"\n\n## Authoritative Existing Libraries (`{API_LIB_REL.as_posix()}/`)\n",
        lib_sources,
        f"\n\n## Reference: QA Architect Agent (`{architect_doc_rel}`)\n",
        architect_doc,
        "\n## Reference: QA Master Agent\n",
        master_doc,
        "\n## Repository Conventions (`agents/CONVENTIONS.md`)\n",
        conventions_doc,
        "\n## Suite Inventory\n```json\n",
        inventory_doc,
        "\n```\n\n## Suite Placement Plan\n```json\n",
        placement_doc,
        "\n```\n\n## Project Domain Context\n",
        context_doc,
        "\n## Existing Backend Implementation\n",
        be_snapshot,
        "\n## Existing QA Tests\n",
        qa_snapshot,
    ]
    return "".join(parts)


def call_gemini_llm(prompt: str) -> str:
    raw_key = os.getenv("GEMINI_API_KEY", "")
    api_key = raw_key.strip().strip('"').strip("'").strip("[]")
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY in your environment or .env file to run this agent.")

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip().strip('"').strip("'")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    if not url.startswith("https://"):
        raise RuntimeError(f"Invalid Gemini request URL: {url!r}")

    payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "\n".join(p.get("text", "") for p in parts if "text" in p).strip()


def extract_python_blocks(markdown: str) -> list[str]:
    return re.findall(r"```(?:python|py)\s*\n(.*?)```", markdown, flags=re.DOTALL | re.IGNORECASE)


def split_library_and_test_blocks(markdown: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Split fenced Python blocks into ([(rel_path, code), ...], test_blocks) using `# FILE:` headers."""
    lib_blocks: list[tuple[str, str]] = []
    test_blocks: list[str] = []
    for block in extract_python_blocks(markdown):
        first_line = block.strip().splitlines()[0] if block.strip() else ""
        m = re.match(r"^\s*#\s*FILE:\s*(.+?)\s*$", first_line)
        if m:
            file_rel = m.group(1).replace("\\", "/")
            if "api/lib/" in file_rel or file_rel.startswith("tests/jobtracker/lib/"):
                if file_rel.startswith("tests/jobtracker/lib/"):
                    file_rel = file_rel.replace("tests/jobtracker/lib/", "tests/jobtracker/api/lib/", 1)
                lib_blocks.append((file_rel, block))
                continue
        test_blocks.append(block)
    return lib_blocks, test_blocks


def call_qa_architect_review(
    qa_repo: Path,
    architect_doc_rel: str,
    audit_markdown: str,
    target_file: Path,
    authoritative_import: str,
) -> str:
    """Second pass: add/update methods on tests/jobtracker/api/lib/* files AND rewrite tests."""
    blocks = extract_python_blocks(audit_markdown)
    if not blocks:
        return audit_markdown

    architect_doc = read_optional_file(qa_repo / architect_doc_rel)
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    lib_sources, methods_by_file, import_hints = load_api_lib_sources(qa_repo)
    hints_text = "\n".join(import_hints) if import_hints else "(No classes detected)"
    existing_target = read_optional_file(target_file) if target_file.exists() else "(Target file does not exist yet)"
    lib_list = ", ".join(methods_by_file.keys()) or f"{API_LIB_REL.as_posix()}/"
    file_stem = target_file_stem(target_file)
    class_name = derive_test_class_name(target_file)

    raw_tests = "\n\n".join(f"```python\n{b.strip()}\n```" for b in blocks)

    review_prompt = (
        "# Role: QA Architect Agent (Library-First, Fixture & OOP Gatekeeper)\n\n"
        "You are reviewing draft backend pytest methods generated by `be_qa_agent.py`.\n"
        f"ALL JobTracker API libraries live in `{API_LIB_REL.as_posix()}/` (existing files: {lib_list}).\n"
        f"Use this EXACT import line: `{authoritative_import}`.\n"
        f"Use this EXACT class name: `{class_name}`.\n"
        f"Name EVERY test method `test_{file_stem}_<Method>_<name_of_test>`.\n\n"
        "## Verified Library Imports & Constructors (USE THESE EXACTLY)\n"
        f"{hints_text}\n\n"
        "## Output Format (EXACTLY up to two fenced python blocks)\n"
        "- ALWAYS output a FIRST fenced ` ```python ` block whose very first line is `# FILE: tests/jobtracker/api/lib/<file>.py` containing valid, runnable Python (`def <method>(self, ...):` methods — NO `...` placeholders) that use `self.base_url` everywhere (NEVER `BASE_URL`) and `self.session.<verb>(...)`, and support BOTH explicit field keyword arguments AND an optional `payload: dict | None = None` dict.\n"
        f"- Output a SECOND fenced ` ```python ` block whose very first line is `# FILE: {target_file.as_posix()}` containing:\n"
        "  1. AT MOST ONE module-level `@pytest.fixture` named `created_job` (no indentation) with an explicit return annotation (e.g., `-> Generator[dict, None, None]:`) and a short docstring describing exactly what it returns/yields, tearing down the created job after `yield`.\n"
        f"  2. Class `{class_name}` containing `def test_{file_stem}_<Method>_<name_of_test>(self, ...):` methods (ALWAYS include `self` as the first argument), each with a short one-line docstring describing what the test is validating.\n\n"
        "## Hard Rules\n"
        "1. NEVER hardcode endpoint strings like `f\"{BASE_URL}/api/jobs/...\"` or call `requests.post(...)` / `requests.get(...)` inside test methods.\n"
        "2. Library methods in `tests/jobtracker/api/lib/*.py` MUST use `self.base_url` everywhere (NEVER undefined `BASE_URL`), use `self.session.<verb>(...)`, and accept BOTH explicit field keyword arguments AND `payload: dict | None = None`.\n"
        "3. Keep ALL valid test methods from the draft (drop only live `/api/scraper/run` tests); do NOT drop tests just to shorten output.\n"
        "4. Do NOT annotate `session` parameters with `Session`, `requests.Session`, or `Any`. Always use `@pytest.fixture` (NEVER bare `@fixture`).\n"
        "5. Always read IDs from returned dicts (`created[\"id\"]`), NEVER invent attributes.\n"
        "6. NEVER use `httpx`, `requests.Session()`, or inline `import requests` / `base_url = ...` inside test methods.\n"
        "7. Do NOT write meta/reasoning comments in the code. Keep comments brief and factual.\n"
        "8. Always use UPPERCASE `requests.codes` constants (`codes.OK`, `codes.CREATED`, `codes.BAD_REQUEST`, `codes.UNPROCESSABLE_ENTITY`, `codes.NOT_FOUND`).\n"
        "9. Remove ALL unused imports and ALL unused local variables inside test methods. Do NOT call unimported helper functions like `gen_company()` or `gen_job_title()`.\n\n"
        f"## QA Architect Spec (`{architect_doc_rel}`)\n"
        f"{architect_doc}\n\n"
        "## Repository Conventions (`agents/CONVENTIONS.md`)\n"
        f"{conventions_doc}\n\n"
        f"## Authoritative Existing Libraries (`{API_LIB_REL.as_posix()}/`)\n"
        f"{lib_sources}\n\n"
        f"## Existing Target File (`{target_file.name}`)\n"
        f"```python\n{existing_target[:8000]}\n```\n\n"
        "## Draft Tests to Rewrite\n"
        f"{raw_tests}\n"
    )

    print("Running QA Architect review & rewrite pass (targeting tests/jobtracker/api/lib)...")
    reviewed = call_gemini_llm(review_prompt)
    if extract_python_blocks(reviewed):
        return reviewed
    print("[WARN] QA Architect pass returned no Python code block; keeping original draft.")
    return audit_markdown


def _normalize_library_snippet(snippet: str) -> str:
    """Fix common LLM mistakes inside library methods: BASE_URL -> self.base_url and raw requests.* calls."""
    fixed = re.sub(r"\{BASE_URL\}", "{self.base_url}", snippet)
    fixed = re.sub(r"\bBASE_URL\b", "self.base_url", fixed)
    fixed = re.sub(
        r"\brequests\.(get|post|put|patch|delete|head|options)\(",
        r"self.session.\1(",
        fixed,
    )
    return fixed


def _sanitize_library_source(source: str) -> str:
    """Final safety sweep so library files never contain stray BASE_URL references."""
    cleaned = re.sub(r"\{BASE_URL\}", "{self.base_url}", source)
    cleaned = re.sub(r"\bBASE_URL\b", "self.base_url", cleaned)
    return cleaned


def _replace_or_append_class_methods(
    original: str,
    method_snippets_dedented: dict[str, str],
) -> tuple[str, int, int]:
    """Replace existing methods in the first class (if changed) and append new ones.

    Returns: (updated_source, replaced_count, appended_count)
    """
    tree = ast.parse(original)
    lines = original.splitlines()
    replaced = 0
    appended = 0

    class_node = next((n for n in tree.body if isinstance(n, ast.ClassDef)), None)
    if class_node is None:
        new_blocks = [textwrap.indent(src, "    ") for src in method_snippets_dedented.values()]
        appended = len(new_blocks)
        return original.rstrip() + "\n\n" + "\n\n".join(new_blocks) + "\n", 0, appended

    existing_spans: dict[str, tuple[int, int, str]] = {}
    for item in class_node.body:
        if isinstance(item, ast.FunctionDef) and not item.name.startswith("__"):
            start_0 = item.lineno - 1
            end_0 = item.end_lineno or len(lines)
            src = textwrap.dedent("\n".join(lines[start_0:end_0]))
            existing_spans[item.name] = (start_0, end_0, src)

    replacements: list[tuple[int, int, str]] = []
    to_append: list[str] = []
    for name, new_src in method_snippets_dedented.items():
        indented_new = textwrap.indent(new_src.strip(), "    ")
        if name in existing_spans:
            start_0, end_0, old_src = existing_spans[name]
            if old_src.strip() != new_src.strip():
                replacements.append((start_0, end_0, indented_new))
                replaced += 1
        else:
            to_append.append(indented_new)
            appended += 1

    new_lines = list(lines)
    for start_0, end_0, replacement in sorted(replacements, key=lambda r: r[0], reverse=True):
        new_lines[start_0:end_0] = replacement.splitlines()

    updated = "\n".join(new_lines).rstrip()
    if to_append:
        updated = updated + "\n\n" + "\n\n".join(to_append)
    return updated + "\n", replaced, appended


def _ensure_library_imports(source: str) -> str:
    """Ensure required stdlib/typing/requests imports are present and grouped cleanly."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source

    used_names: set[str] = set()
    existing_imports: list[str] = []
    import_line_nums: set[int] = set()

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            import_line_nums.add(node.lineno)
            lines_slice = source.splitlines()[node.lineno - 1 : node.end_lineno or node.lineno]
            existing_imports.append("\n".join(lines_slice).strip())
        else:
            for n in ast.walk(node):
                if isinstance(n, ast.Name):
                    used_names.add(n.id)
                elif isinstance(n, ast.Attribute):
                    root = n
                    while isinstance(root, ast.Attribute):
                        root = root.value
                    if isinstance(root, ast.Name):
                        used_names.add(root.id)

    required_stdlib: list[str] = []
    if "os" in used_names:
        required_stdlib.append("import os")

    typing_syms = [
        sym for sym in ("Any", "Dict", "Generator", "List", "Optional", "Tuple")
        if sym in used_names
    ]
    if typing_syms:
        required_stdlib.append(f"from typing import {', '.join(typing_syms)}")

    required_third_party: list[str] = []
    if "requests" in used_names:
        required_third_party.append("import requests")
    if "Response" in used_names:
        required_third_party.append("from requests import Response")
    if "codes" in used_names:
        required_third_party.append("from requests import codes")

    merged_imports: list[str] = []
    seen: set[str] = set()
    for line in existing_imports + required_stdlib + required_third_party:
        norm = re.sub(r"\s+", " ", line.strip())
        if norm and norm not in seen:
            seen.add(norm)
            merged_imports.append(line.strip())

    stdlib_mods = {"os", "sys", "json", "re", "typing", "pathlib"}
    stdlib = sorted(l for l in merged_imports if l.split()[1].split(".")[0] in stdlib_mods)
    third_party = sorted(l for l in merged_imports if l not in stdlib)

    groups = [g for g in (stdlib, third_party) if g]
    import_block = "\n\n".join("\n".join(g) for g in groups)

    body_lines = [
        line for idx, line in enumerate(source.splitlines(), start=1) if idx not in import_line_nums
    ]
    body = "\n".join(body_lines).lstrip("\n")
    if import_block:
        return f"{import_block}\n\n\n{body}\n"
    return body + "\n"


def _scaffold_library_file(target_lib: Path, snippets_by_name: dict[str, str]) -> str:
    """Create a new API library class file when the target library does not exist."""
    stem = target_lib.stem.lower()
    class_name = "".join(part.capitalize() for part in stem.split("_") if part) or "ApiClient"
    base_url_expr = 'os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")'
    init_block = textwrap.dedent(
        f"""\
            def __init__(self, session, base_url: str | None = None) -> None:
                self.session = session
                self.base_url = (base_url or {base_url_expr}).rstrip("/")
                self.status_code: int | None = None
        """
    )
    method_blocks = [textwrap.indent(src.strip(), "    ") for src in snippets_by_name.values()]
    body = textwrap.indent(init_block, "    ") + "\n\n" + "\n\n".join(method_blocks)
    raw_source = f"import os\n\n\nclass {class_name}:\n{body}\n"
    return _sanitize_library_source(_ensure_library_imports(raw_source))


def apply_library_methods(
    qa_repo: Path,
    lib_blocks: list[tuple[str, str]],
    dry_run: bool = False,
) -> tuple[bool, str, set[str]]:
    """If the library file exists, update/add missing methods; if not, create it."""
    if not lib_blocks:
        return True, "", set()

    handled_methods: set[str] = set()
    messages: list[str] = []

    for idx, (file_rel, raw_code) in enumerate(lib_blocks, start=1):
        target_lib = (qa_repo / file_rel).resolve()
        file_existed = target_lib.exists()

        cleaned = re.sub(r"^\s*#\s*FILE:.*\n", "", raw_code, count=1)
        code = textwrap.dedent(cleaned)
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            preview = "\n".join(code.splitlines()[:8])
            print(f"[WARN] Skipped library block #{idx} due to SyntaxError: {exc}\n{preview}")
            continue

        lines = code.splitlines()
        snippets_by_name: dict[str, str] = {}
        class_nodes = [n for n in tree.body if isinstance(n, ast.ClassDef)]

        if class_nodes:
            for cls in class_nodes:
                for node in cls.body:
                    if isinstance(node, ast.FunctionDef) and not node.name.startswith("__"):
                        snippet = textwrap.dedent(
                            "\n".join(lines[node.lineno - 1 : node.end_lineno or len(lines)])
                        )
                        snippets_by_name[node.name] = _normalize_library_snippet(snippet)
                        handled_methods.add(node.name)
        else:
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and not node.name.startswith("__"):
                    snippet = textwrap.dedent(
                        "\n".join(lines[node.lineno - 1 : node.end_lineno or len(lines)])
                    )
                    snippets_by_name[node.name] = _normalize_library_snippet(snippet)
                    handled_methods.add(node.name)

        if not snippets_by_name:
            messages.append(f"No library methods in block #{idx}.")
            continue

        rel_name = target_lib.relative_to(qa_repo).as_posix()

        if not file_existed:
            updated = _scaffold_library_file(target_lib, snippets_by_name)
            if dry_run:
                messages.append(f"[DRY-RUN] Would create {rel_name} with {len(snippets_by_name)} method(s)")
                continue
            target_lib.parent.mkdir(parents=True, exist_ok=True)
            init_file = target_lib.parent / "__init__.py"
            if not init_file.exists():
                init_file.write_text("", encoding="utf-8")
            target_lib.write_text(updated, encoding="utf-8")
            compile_res = subprocess.run(
                ["python", "-m", "py_compile", str(target_lib)],
                capture_output=True,
                text=True,
            )
            if compile_res.returncode != 0:
                target_lib.unlink(missing_ok=True)
                return False, f"py_compile failed; removed {target_lib}:\n{compile_res.stderr}", set()
            messages.append(f"Created {rel_name} with {len(snippets_by_name)} method(s)")
            continue

        original = target_lib.read_text(encoding="utf-8")
        try:
            updated, replaced, appended = _replace_or_append_class_methods(original, snippets_by_name)
            updated = _sanitize_library_source(_ensure_library_imports(updated))
        except SyntaxError as exc:
            messages.append(f"[WARN] Could not parse {target_lib.name} for method update: {exc}")
            continue

        if updated == original:
            messages.append(f"No library changes needed in {rel_name}.")
            continue

        if dry_run:
            messages.append(
                f"[DRY-RUN] Would update {rel_name} (replaced {replaced}, appended {appended})"
            )
            continue

        target_lib.write_text(updated, encoding="utf-8")

        compile_res = subprocess.run(
            ["python", "-m", "py_compile", str(target_lib)],
            capture_output=True,
            text=True,
        )
        if compile_res.returncode != 0:
            target_lib.write_text(original, encoding="utf-8")
            return False, f"py_compile failed; rolled back {target_lib}:\n{compile_res.stderr}", set()

        messages.append(f"Updated {rel_name} (replaced {replaced}, appended {appended})")

    return True, "\n".join(messages), handled_methods


def strip_unused_test_variables(method_src: str) -> str:
    """Remove unused pure/non-call local variable assignments inside a test method."""
    try:
        tree = ast.parse(method_src)
    except SyntaxError:
        return method_src

    if not tree.body or not isinstance(tree.body[0], ast.FunctionDef):
        return method_src

    func = tree.body[0]
    assigned_lines: dict[int, tuple[str, ast.AST]] = {}
    for stmt in func.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            name = stmt.targets[0].id
            if not name.startswith("_"):
                assigned_lines[stmt.lineno] = (name, stmt.value)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            name = stmt.target.id
            if not name.startswith("_"):
                assigned_lines[stmt.lineno] = (name, stmt.value)

    if not assigned_lines:
        return method_src

    used_names: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used_names.add(node.id)

    drop_lines: set[int] = set()
    for lineno, (name, value_node) in assigned_lines.items():
        if name not in used_names:
            has_call = any(isinstance(n, ast.Call) for n in ast.walk(value_node))
            if not has_call:
                drop_lines.add(lineno)

    if not drop_lines:
        return method_src

    lines = method_src.splitlines()
    kept = [line for idx, line in enumerate(lines, start=1) if idx not in drop_lines]
    return "\n".join(kept)


def _strip_session_annotations(params: str) -> str:
    """Remove `: Session`, `: requests.Session`, or `session: Any` annotations from pytest params."""
    if not params.strip():
        return ""
    cleaned_parts: list[str] = []
    for part in params.split(","):
        p = part.strip()
        if not p:
            continue
        p = re.sub(r"\s*:\s*(?:requests\.)?Session\b", "", p)
        p = re.sub(r"\bsession\s*:\s*Any\b", "session", p)
        cleaned_parts.append(p)
    return ", ".join(cleaned_parts)


def sanitize_undefined_generators(source: str) -> str:
    """Replace unimported gen_company() / gen_job_title() calls with deterministic literals."""
    replacements = {
        r"\bgen_company\(\)": '"QA Test Corp"',
        r"\bgen_job_title\(\)": '"QA Automation Engineer"',
    }
    cleaned = source
    for pattern, literal in replacements.items():
        cleaned = re.sub(pattern, literal, cleaned)
    return cleaned


def normalize_generated_method(dedented: str, raw_name: str, file_stem: str) -> str:
    dedented = sanitize_undefined_generators(dedented)
    dedented = re.sub(
        r'^[ \t]*(?:import requests|import httpx|session\s*=\s*requests\.Session\(\)|client\s*=\s*httpx\.Client\([^\n]*\)|client\.close\(\)|base_url\s*=\s*os\.getenv\([^\n]+\))[ \t]*\n',
        "",
        dedented,
        flags=re.MULTILINE,
    )
    dedented = re.sub(
        r'^[ \t]*base_url\s*=\s*["\']https?://localhost:\d+/?["\'][ \t]*\n',
        "",
        dedented,
        flags=re.MULTILINE,
    )
    dedented = re.sub(
        r'^[ \t]*#.*(?:Rule\s+\d+|JobsClient wraps|Wait,|Let\'s use|matching the target file|permitted for un-wrapped).*?\n',
        "",
        dedented,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    dedented = re.sub(r"\{base_url\}", "{BASE_URL}", dedented)

    normalized_name = normalize_test_method_name(raw_name, dedented, file_stem)

    def _rewrite_sig(match: re.Match[str]) -> str:
        params = _strip_session_annotations(match.group(2))
        return_ann = match.group(3) or ""
        if not params:
            return f"def {normalized_name}(self){return_ann}"
        first_arg = params.split(",")[0].split(":")[0].strip()
        if first_arg == "self":
            return f"def {normalized_name}({params}){return_ann}"
        return f"def {normalized_name}(self, {params}){return_ann}"

    lines = dedented.splitlines()
    if lines:
        lines[0] = re.sub(
            r"^def\s+(test_[A-Za-z0-9_]+)\(([^)]*)\)(\s*->\s*[^:]+)?",
            _rewrite_sig,
            lines[0],
            count=1,
        )
    cleaned = "\n".join(lines)
    return strip_unused_test_variables(cleaned)


def audit_method_conventions(method_src: str, known_lib_methods: set[str]) -> list[str]:
    issues: list[str] = []
    if "requests.Session()" in method_src:
        issues.append("raw requests.Session() usage")
    if "httpx." in method_src:
        issues.append("httpx usage")
    if "VALID_TABLES" in method_src:
        issues.append("undefined VALID_TABLES reference")
    if "jobs.job_id" in method_src:
        issues.append('unverified jobs.job_id attribute (use created["id"])')
    if re.search(r"\bgen_(?:company|job_title)\s*\(", method_src):
        issues.append("unimported gen_* helper call")
    if re.search(r'["\'](?:\{BASE_URL\})?/api/', method_src):
        issues.append("hardcoded /api/... endpoint string in test method")
    if known_lib_methods:
        called = set(re.findall(r"\b(?:jobs|jobs_client|client|buckets)\.([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", method_src))
        unknown = sorted(m for m in called if m not in known_lib_methods)
        if unknown:
            issues.append(f"unverified library method(s): {', '.join(unknown)}")
    return issues


def _method_fingerprint(source: str) -> str:
    """Return a name- and docstring-independent AST fingerprint for duplicate detection."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return re.sub(r"\s+", " ", source.strip())
    if tree.body and isinstance(tree.body[0], ast.FunctionDef):
        func = tree.body[0]
        func.name = "<test>"
        if (
            func.body
            and isinstance(func.body[0], ast.Expr)
            and isinstance(func.body[0].value, ast.Constant)
            and isinstance(func.body[0].value.value, str)
        ):
            func.body = func.body[1:]
    return ast.dump(tree)


def _extract_existing_fingerprints(source: str) -> set[str]:
    fingerprints: set[str] = set()
    if not source.strip():
        return fingerprints
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return fingerprints
    lines = source.splitlines()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            end = node.end_lineno or len(lines)
            snippet = textwrap.dedent("\n".join(lines[node.lineno - 1 : end]))
            fingerprints.add(_method_fingerprint(snippet))
    return fingerprints


def _unique_name(candidate: str, existing_names: set[str]) -> str:
    if candidate not in existing_names:
        return candidate
    idx = 2
    while f"{candidate}_{idx}" in existing_names:
        idx += 1
    return f"{candidate}_{idx}"


def extract_fixtures_and_methods_from_blocks(
    blocks: list[str],
    existing_names: set[str],
    existing_fingerprints: set[str],
    known_lib_methods: set[str],
    file_stem: str,
    strict_conventions: bool = False,
    allow_duplicate_names: bool = False,
) -> tuple[list[str], list[str], int, int]:
    added_fixtures: list[str] = []
    added_methods: list[str] = []
    total_found = 0
    skipped_existing = 0

    for idx, raw_code in enumerate(blocks, start=1):
        cleaned = re.sub(r"^\s*#\s*FILE:.*\n", "", raw_code, count=1)
        code = sanitize_undefined_generators(textwrap.dedent(cleaned))
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            print(f"[WARN] Skipped Python block #{idx} due to SyntaxError: {exc}")
            continue
        lines = code.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            is_fixture = any(
                (isinstance(d, ast.Attribute) and d.attr == "fixture")
                or (isinstance(d, ast.Name) and d.id == "fixture")
                or (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "fixture")
                for d in node.decorator_list
            )
            if is_fixture:
                if node.name in existing_names or len(added_fixtures) >= 1:
                    continue
                dec_start = min(d.lineno for d in node.decorator_list) - 1
                end = node.end_lineno or len(lines)
                fixture_src = textwrap.dedent("\n".join(lines[dec_start:end]))
                fixture_lines = fixture_src.splitlines()
                if fixture_lines:
                    fixture_lines[0] = re.sub(r"^\s*@fixture\b", "@pytest.fixture", fixture_lines[0])
                for i, line in enumerate(fixture_lines):
                    if line.startswith("def "):
                        fixture_lines[i] = re.sub(
                            r"^(def\s+[A-Za-z0-9_]+)\(([^)]*)\)",
                            lambda m: f"{m.group(1)}({_strip_session_annotations(m.group(2))})",
                            line,
                        )
                        break
                added_fixtures.append("\n".join(fixture_lines))
                existing_names.add(node.name)
                continue

            if node.name.startswith("test_"):
                body_src = "\n".join(lines[node.lineno - 1 : node.end_lineno or len(lines)])
                if "scraper_run" in node.name or "/api/scraper/run" in body_src:
                    print(f"[INFO] Skipped prohibited live scraper test: {node.name}")
                    continue
                total_found += 1
                dedented = normalize_generated_method(textwrap.dedent(body_src), node.name, file_stem)
                base_name = normalize_test_method_name(node.name, dedented, file_stem)
                fingerprint = _method_fingerprint(dedented)

                if fingerprint in existing_fingerprints:
                    skipped_existing += 1
                    print(f"[INFO] Skipped AST-duplicate test: {base_name}")
                    continue

                if base_name in existing_names and not allow_duplicate_names:
                    skipped_existing += 1
                    print(f"[INFO] Skipped duplicate test name: {base_name}")
                    continue

                final_name = (
                    _unique_name(base_name, existing_names)
                    if allow_duplicate_names
                    else base_name
                )
                if final_name != base_name:
                    dedented = re.sub(
                        rf"^def\s+{re.escape(base_name)}\b",
                        f"def {final_name}",
                        dedented,
                        count=1,
                        flags=re.MULTILINE,
                    )
                try:
                    ast.parse(dedented)
                except SyntaxError as exc:
                    print(f"[WARN] Skipped malformed test {final_name} after normalization: {exc}")
                    continue
                issues = audit_method_conventions(dedented, known_lib_methods)
                if issues:
                    print(f"[WARN] {final_name} flagged by convention check: {', '.join(issues)}")
                    if strict_conventions:
                        continue
                indented = textwrap.indent(dedented, "    ")
                added_methods.append(indented)
                existing_names.add(final_name)
                existing_fingerprints.add(fingerprint)

    return added_fixtures, added_methods, total_found, skipped_existing


def insert_fixtures_at_top(source: str, fixtures: list[str]) -> str:
    if not fixtures:
        return source
    fixture_block = "\n\n" + "\n\n".join(fixtures) + "\n\n"
    match = re.search(r"^class\s+", source, flags=re.MULTILINE)
    if match:
        idx = match.start()
        return source[:idx].rstrip() + fixture_block + source[idx:]
    return source.rstrip() + fixture_block


def optimize_file_imports(source: str) -> str:
    """Remove unused imports (accounting for annotations) and group stdlib / third-party / local."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source

    used_names: set[str] = set()
    import_line_nums: set[int] = set()
    import_entries: list[tuple[int, str, list[str]]] = []

    for node in tree.body:
        if isinstance(node, ast.Import):
            import_line_nums.add(node.lineno)
            aliases = [a.asname or a.name.split(".")[0] for a in node.names]
            line = "import " + ", ".join(
                f"{a.name} as {a.asname}" if a.asname else a.name for a in node.names
            )
            import_entries.append((node.lineno, line, aliases))
        elif isinstance(node, ast.ImportFrom):
            import_line_nums.add(node.lineno)
            mod = node.module or ""
            aliases = [a.asname or a.name for a in node.names]
            line = f"from {mod} import " + ", ".join(
                f"{a.name} as {a.asname}" if a.asname else a.name for a in node.names
            )
            import_entries.append((node.lineno, line, aliases))
        else:
            for n in ast.walk(node):
                if isinstance(n, ast.Name):
                    used_names.add(n.id)
                elif isinstance(n, ast.Attribute):
                    root = n
                    while isinstance(root, ast.Attribute):
                        root = root.value
                    if isinstance(root, ast.Name):
                        used_names.add(root.id)

    has_fixture = (
        "@pytest.fixture" in source
        or re.search(r"^\s*@fixture\b", source, flags=re.MULTILINE) is not None
    )
    has_test_class = re.search(r"^class\s+Test[A-Za-z0-9_]*\b", source, flags=re.MULTILINE) is not None
    kept_lines: list[str] = []
    imported_names: set[str] = set()
    for _, line, aliases in import_entries:
        if any(a in used_names for a in aliases) or ((has_fixture or has_test_class) and "pytest" in aliases):
            kept_lines.append(line)
            imported_names.update(aliases)

    if (has_fixture or has_test_class) and "pytest" not in imported_names:
        kept_lines.append("import pytest")
        imported_names.add("pytest")

    typing_candidates = ("Any", "Dict", "Generator", "List", "Optional", "Tuple")
    missing_typing = [sym for sym in typing_candidates if sym in used_names and sym not in imported_names]
    if missing_typing:
        existing_typing_idx = next(
            (i for i, l in enumerate(kept_lines) if l.startswith("from typing import ")),
            None,
        )
        if existing_typing_idx is not None:
            existing_syms = [
                s.strip()
                for s in kept_lines[existing_typing_idx].split("from typing import ", 1)[1].split(",")
                if s.strip()
            ]
            merged = sorted(set(existing_syms) | set(missing_typing))
            kept_lines[existing_typing_idx] = f"from typing import {', '.join(merged)}"
        else:
            kept_lines.append(f"from typing import {', '.join(sorted(missing_typing))}")

    stdlib_mods = {"os", "sys", "json", "re", "typing", "pathlib"}
    stdlib = sorted(l for l in kept_lines if l.split()[1].split(".")[0] in stdlib_mods)
    local = sorted(l for l in kept_lines if "tests." in l)
    third_party = sorted(l for l in kept_lines if l not in stdlib and l not in local)

    groups = [g for g in (stdlib, third_party, local) if g]
    optimized_imports = "\n\n".join("\n".join(g) for g in groups)

    body_lines = [
        line for idx, line in enumerate(source.splitlines(), start=1) if idx not in import_line_nums
    ]
    body = "\n".join(body_lines).lstrip("\n")
    if optimized_imports:
        return f"{optimized_imports}\n\n\n{body}\n"
    return body + "\n"


def apply_be_tests_to_file(
    qa_repo: Path,
    target_file: Path,
    test_blocks: list[str],
    known_lib_methods: set[str],
    dry_run: bool = False,
    strict_conventions: bool = False,
    allow_duplicate_names: bool = False,
) -> tuple[bool, str]:
    file_existed = target_file.exists()
    original = target_file.read_text(encoding="utf-8") if file_existed else ""
    existing_names = set(re.findall(r"def ([A-Za-z0-9_]+)\s*\(", original))
    existing_fingerprints = _extract_existing_fingerprints(original)
    authoritative_import = resolve_authoritative_import(qa_repo, target_file)
    file_stem = target_file_stem(target_file)
    class_name = derive_test_class_name(target_file)

    new_fixtures, new_methods, total_found, skipped_existing = extract_fixtures_and_methods_from_blocks(
        test_blocks,
        existing_names,
        existing_fingerprints,
        known_lib_methods,
        file_stem=file_stem,
        strict_conventions=strict_conventions,
        allow_duplicate_names=allow_duplicate_names,
    )
    if not new_methods and not new_fixtures:
        if total_found == 0:
            return False, f"No parseable Python test_* methods found in audit output ({len(test_blocks)} code block(s) scanned)."
        return (
            True,
            f"No new Python test methods to append to {target_file} "
            f"({skipped_existing}/{total_found} already present or filtered).",
        )

    combined_text = "\n".join(new_fixtures + new_methods)
    needs_requests = "requests.Session" in combined_text or "requests." in combined_text
    needs_base_url = "BASE_URL" in combined_text
    needs_generator = "Generator" in combined_text
    needs_any = "Any" in combined_text

    if not file_existed:
        header_lines = []
        if needs_base_url:
            header_lines.append("import os")
        typing_imports = []
        if needs_any:
            typing_imports.append("Any")
        if needs_generator:
            typing_imports.append("Generator")
        if typing_imports:
            header_lines.append(f"from typing import {', '.join(typing_imports)}")
        header_lines.append("import pytest")
        if needs_requests:
            header_lines.append("import requests")
        header_lines.append("from requests import codes")
        header_lines.append(authoritative_import)
        header = "\n".join(header_lines) + "\n\n"
        base_url_block = 'BASE_URL = os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")\n\n\n' if needs_base_url else ""
        fixture_section = ("\n\n".join(new_fixtures) + "\n\n\n") if new_fixtures else ""
        updated = (
            header
            + base_url_block
            + fixture_section
            + f"class {class_name}:\n"
            + "\n\n".join(new_methods)
            + "\n"
        )
        action = "Created"
    else:
        updated = original
        updated = re.sub(
            r"^from\s+tests\.jobtracker(?:\.api)?\.lib\.[A-Za-z0-9_]+\s+import\s+.*\n",
            "",
            updated,
            flags=re.MULTILINE,
        )
        if "import pytest" not in updated:
            updated = "import pytest\n" + updated
        if needs_generator and "Generator" not in updated:
            updated = "from typing import Generator\n" + updated
        if needs_any and "Any" not in updated:
            updated = "from typing import Any\n" + updated
        if needs_requests and not re.search(r"^import requests\b", updated, flags=re.MULTILINE):
            updated = "import requests\n" + updated
        if "from requests import codes" not in updated:
            updated = "from requests import codes\n" + updated
        if authoritative_import not in updated:
            if "from requests import codes\n" in updated:
                updated = updated.replace(
                    "from requests import codes\n",
                    f"from requests import codes\n{authoritative_import}\n",
                    1,
                )
            else:
                updated = f"{authoritative_import}\n" + updated
        if new_fixtures:
            updated = insert_fixtures_at_top(updated, new_fixtures)
        if new_methods:
            addition = "\n\n" + "\n\n".join(new_methods) + "\n"
            updated = updated.rstrip() + addition
        action = "Appended"

    updated = optimize_file_imports(updated)

    if dry_run:
        verb = "create" if not file_existed else "update"
        return (
            True,
            f"[DRY-RUN] Would {verb} {target_file} with {len(new_fixtures)} top-level fixture(s) and {len(new_methods)} test(s) ({skipped_existing} duplicate(s) skipped)",
        )

    target_file.parent.mkdir(parents=True, exist_ok=True)
    target_file.write_text(updated, encoding="utf-8")

    compile_res = subprocess.run(
        ["python", "-m", "py_compile", str(target_file)],
        capture_output=True,
        text=True,
    )
    if compile_res.returncode != 0:
        if file_existed:
            target_file.write_text(original, encoding="utf-8")
        else:
            target_file.unlink(missing_ok=True)
        return False, f"py_compile failed; rolled back {target_file}:\n{compile_res.stderr}"

    return (
        True,
        f"{action} {len(new_fixtures)} top-level fixture(s) and {len(new_methods)} test(s) in {target_file} "
        f"({skipped_existing} duplicate(s) skipped)",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Backend QA coverage audit agent.")
    parser.add_argument("--repo", default="tgeving/jobtracker-backend")
    parser.add_argument("--be-repo", default="../jobtracker-backend")
    parser.add_argument("--qa-repo", default=".")
    parser.add_argument("--tests-subdir", default="tests/jobtracker/api")
    parser.add_argument("--openapi-url", default="http://localhost:8000/openapi.json")
    parser.add_argument(
        "--architect-doc",
        default="agents/prompts/qa_architect.md",
        help="Path (relative to qa-repo) to the qa_architect agent prompt/conventions doc.",
    )
    parser.add_argument("--out", default="")
    parser.add_argument("--skip-llm", action="store_true", help="Reuse existing --out markdown file instead of calling Gemini.")
    parser.add_argument("--no-architect-review", action="store_true", help="Skip the QA Architect rewrite pass.")
    parser.add_argument("--strict-conventions", action="store_true", help="Skip any test method that triggers a convention warning.")
    parser.add_argument("--allow-duplicate-names", action="store_true", help="Append _2/_3 suffixes instead of skipping duplicate test names.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Patch existing library in tests/jobtracker/api/lib/ and append tests.")
    parser.add_argument("--apply-dry-run", action="store_true", help="Preview library & test changes without modifying files.")
    parser.add_argument("--target-file", default="tests/jobtracker/api/test_jobs.py")
    args = parser.parse_args()

    qa_repo = Path(args.qa_repo).resolve()
    be_repo = Path(args.be_repo).resolve()
    target_path = (qa_repo / args.target_file).resolve()
    load_env_file(qa_repo / ".env")
    _, methods_by_file, _ = load_api_lib_sources(qa_repo)
    known_lib_methods = set().union(*methods_by_file.values()) if methods_by_file else set()
    authoritative_import = resolve_authoritative_import(qa_repo, target_path)

    if args.skip_llm:
        if not args.out or not Path(args.out).exists():
            raise SystemExit("--skip-llm requires --out pointing to an existing markdown file.")
        markdown = Path(args.out).read_text(encoding="utf-8")
        print(f"Reusing existing audit from {args.out}")
    else:
        prompt = build_be_qa_prompt(
            repo=args.repo,
            be_repo=be_repo,
            qa_repo=qa_repo,
            tests_subdir=args.tests_subdir,
            openapi_url=args.openapi_url,
            architect_doc_rel=args.architect_doc,
            authoritative_import=authoritative_import,
            target_file=target_path,
        )

        if args.dry_run:
            print(prompt)
            return

        markdown = call_gemini_llm(prompt)
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(markdown, encoding="utf-8")
            print(f"Wrote audit to {out_path}")
        else:
            print(markdown)

    if args.apply or args.apply_dry_run:
        tests_markdown = markdown
        if not args.no_architect_review and not args.skip_llm:
            tests_markdown = call_qa_architect_review(
                qa_repo=qa_repo,
                architect_doc_rel=args.architect_doc,
                audit_markdown=markdown,
                target_file=target_path,
                authoritative_import=authoritative_import,
            )
            if args.out:
                reviewed_out = Path(args.out).with_name(f"{Path(args.out).stem}_reviewed.md")
                reviewed_out.write_text(tests_markdown, encoding="utf-8")
                print(f"Wrote QA Architect-reviewed output to {reviewed_out}")

        conftest_ok, conftest_msg = ensure_conftest_hierarchy(
            qa_repo=qa_repo,
            target_file=target_path,
            dry_run=args.apply_dry_run,
        )
        if conftest_msg:
            print(conftest_msg)
        if not conftest_ok:
            raise SystemExit(1)

        lib_blocks, test_blocks = split_library_and_test_blocks(tests_markdown)
        lib_ok, lib_msg, updated_methods = apply_library_methods(
            qa_repo, lib_blocks, dry_run=args.apply_dry_run
        )
        if lib_msg:
            print(lib_msg)
        if not lib_ok:
            raise SystemExit(1)

        all_lib_methods = known_lib_methods | updated_methods
        ok, msg = apply_be_tests_to_file(
            qa_repo=qa_repo,
            target_file=target_path,
            test_blocks=test_blocks,
            known_lib_methods=all_lib_methods,
            dry_run=args.apply_dry_run,
            strict_conventions=args.strict_conventions,
            allow_duplicate_names=args.allow_duplicate_names,
        )
        print(msg)
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
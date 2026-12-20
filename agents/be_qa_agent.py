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

    return "from tests.jobtracker.lib.jobs import JobsClient"


def build_be_qa_prompt(
    repo: str,
    be_repo: Path,
    qa_repo: Path,
    tests_subdir: str,
    openapi_url: str,
    architect_doc_rel: str,
    authoritative_import: str,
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
        f"- ALL JobTracker API library classes/helpers live in `{API_LIB_REL.as_posix()}/`. NEVER create a `tests/jobtracker/lib/` folder.\n",
        "- Prefer adding missing endpoint methods to the existing library file inside `tests/jobtracker/api/lib/` (such as `get_buckets.py`) instead of creating a new library file.\n",
        "- Always use library class methods inside tests—NEVER hardcode endpoint strings like `f\"{BASE_URL}/api/jobs/...\"` in test methods.\n",
        "- Define AT MOST ONE module-level `@pytest.fixture` (`created_job`) with an explicit return type annotation and docstring stating what it returns/yields, and delete the created job in teardown.\n",
        "- Every `def test_...` method MUST include a short one-line docstring describing what the test is validating.\n",
        "- Do NOT use `httpx`, `requests.Session()`, inline `import requests`, or `base_url = os.getenv(...)` inside a `def test_*` method.\n",
        "- Do NOT write meta or reasoning comments inside generated code (keep comments short and factual).\n",
        "- Always use UPPERCASE `requests.codes` constants (`codes.OK`, `codes.CREATED`, `codes.BAD_REQUEST`, `codes.UNPROCESSABLE_ENTITY`, `codes.NOT_FOUND`).\n",
        "- Never reference undefined globals (such as `VALID_TABLES`).\n",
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
    """Second pass: add missing methods to existing tests/jobtracker/api/lib/* files AND rewrite tests."""
    blocks = extract_python_blocks(audit_markdown)
    if not blocks:
        return audit_markdown

    architect_doc = read_optional_file(qa_repo / architect_doc_rel)
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    lib_sources, methods_by_file, import_hints = load_api_lib_sources(qa_repo)
    hints_text = "\n".join(import_hints) if import_hints else "(No classes detected)"
    existing_target = read_optional_file(target_file) if target_file.exists() else "(Target file does not exist yet)"
    lib_list = ", ".join(methods_by_file.keys()) or f"{API_LIB_REL.as_posix()}/"

    raw_tests = "\n\n".join(f"```python\n{b.strip()}\n```" for b in blocks)

    review_prompt = (
        "# Role: QA Architect Agent (Library-First, Fixture & OOP Gatekeeper)\n\n"
        "You are reviewing draft backend pytest methods generated by `be_qa_agent.py`.\n"
        f"ALL JobTracker API libraries live in `{API_LIB_REL.as_posix()}/` (existing files: {lib_list}).\n"
        f"Use this EXACT import line: `{authoritative_import}`.\n\n"
        "## Verified Library Imports & Constructors (USE THESE EXACTLY)\n"
        f"{hints_text}\n\n"
        "## Output Format (EXACTLY up to two fenced python blocks)\n"
        "- If new library methods are needed, output a FIRST fenced ` ```python ` block whose very first line is `# FILE: tests/jobtracker/api/lib/<existing_file>.py` containing ONLY the new `def <method>(self, ...):` methods to append.\n"
        "- Output a SECOND fenced ` ```python ` block whose very first line is `# FILE: tests/jobtracker/api/test_jobs.py` containing:\n"
        "  1. AT MOST ONE module-level `@pytest.fixture` named `created_job` (no indentation) with an explicit return annotation (e.g., `-> Generator[dict, None, None]:`) and a short docstring describing exactly what it returns/yields, tearing down the created job after `yield`.\n"
        "  2. The final `def test_...(self, ...):` methods, each with a short one-line docstring describing what the test is validating.\n\n"
        "## Hard Rules\n"
        "1. NEVER hardcode endpoint strings like `f\"{BASE_URL}/api/jobs/...\"` or call `requests.post(...)` / `requests.get(...)` inside test methods.\n"
        "2. Keep ALL valid test methods from the draft (drop only live `/api/scraper/run` tests).\n"
        "3. Always read IDs from returned dicts (`created[\"id\"]`), NEVER invent attributes.\n"
        "4. NEVER use `httpx`, `requests.Session()`, or inline `import requests` / `base_url = ...` inside test methods.\n"
        "5. Do NOT write meta/reasoning comments in the code. Keep comments brief and factual.\n"
        "6. Always use UPPERCASE `requests.codes` constants (`codes.OK`, `codes.CREATED`, `codes.BAD_REQUEST`, `codes.UNPROCESSABLE_ENTITY`, `codes.NOT_FOUND`).\n\n"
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


def apply_library_methods(
    qa_repo: Path,
    lib_blocks: list[tuple[str, str]],
    dry_run: bool = False,
) -> tuple[bool, str, set[str]]:
    """Append newly generated methods into the existing library file under tests/jobtracker/api/lib/."""
    if not lib_blocks:
        return True, "", set()

    lib_dir = qa_repo / API_LIB_REL
    existing_lib_files = [p for p in sorted(lib_dir.glob("*.py")) if p.name != "__init__.py"] if lib_dir.exists() else []
    added_methods: set[str] = set()
    messages: list[str] = []

    for idx, (file_rel, raw_code) in enumerate(lib_blocks, start=1):
        target_lib = (qa_repo / file_rel).resolve()
        if not target_lib.exists() and existing_lib_files:
            preferred = next((p for p in existing_lib_files if "get_buckets" in p.name), existing_lib_files[0])
            print(f"[INFO] Redirected new library patch {file_rel} -> existing {preferred.relative_to(qa_repo).as_posix()}")
            target_lib = preferred

        if not target_lib.exists():
            messages.append(f"[WARN] Library target not found and no existing library to append to: {target_lib}")
            continue

        original = target_lib.read_text(encoding="utf-8")
        existing_methods = set(re.findall(r"^\s*def\s+([A-Za-z0-9_]+)\s*\(", original, flags=re.MULTILINE))
        cleaned = re.sub(r"^\s*#\s*FILE:.*\n", "", raw_code, count=1)
        code = textwrap.dedent(cleaned)
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            print(f"[WARN] Skipped library block #{idx} due to SyntaxError: {exc}")
            continue

        lines = code.splitlines()
        new_snippets: list[str] = []
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("__"):
                if node.name in existing_methods:
                    continue
                snippet = textwrap.dedent("\n".join(lines[node.lineno - 1 : node.end_lineno or len(lines)]))
                new_snippets.append(textwrap.indent(snippet, "    "))
                existing_methods.add(node.name)
                added_methods.add(node.name)

        if not new_snippets:
            messages.append(f"No new methods needed in {target_lib.relative_to(qa_repo).as_posix()}.")
            continue

        if dry_run:
            messages.append(
                f"[DRY-RUN] Would append {len(new_snippets)} method(s) to {target_lib.relative_to(qa_repo).as_posix()}"
            )
            continue

        updated = original.rstrip() + "\n\n" + "\n\n".join(new_snippets) + "\n"
        target_lib.write_text(updated, encoding="utf-8")

        compile_res = subprocess.run(
            ["python", "-m", "py_compile", str(target_lib)],
            capture_output=True,
            text=True,
        )
        if compile_res.returncode != 0:
            target_lib.write_text(original, encoding="utf-8")
            return False, f"py_compile failed; rolled back {target_lib}:\n{compile_res.stderr}", set()

        messages.append(f"Appended {len(new_snippets)} method(s) to {target_lib.relative_to(qa_repo).as_posix()}")

    return True, "\n".join(messages), added_methods


def normalize_generated_method(dedented: str) -> str:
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
    if re.match(r"^def test_[A-Za-z0-9_]+\(\s*\):", dedented):
        dedented = re.sub(
            r"^(def test_[A-Za-z0-9_]+\()\s*\):",
            r"\1self):",
            dedented,
            count=1,
        )
    return dedented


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
    if re.search(r'["\'](?:\{BASE_URL\})?/api/', method_src):
        issues.append("hardcoded /api/... endpoint string in test method")
    if known_lib_methods:
        called = set(re.findall(r"\b(?:jobs|jobs_client|client|buckets)\.([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", method_src))
        unknown = sorted(m for m in called if m not in known_lib_methods)
        if unknown:
            issues.append(f"unverified library method(s): {', '.join(unknown)}")
    return issues


def extract_fixtures_and_methods_from_blocks(
    blocks: list[str],
    existing_names: set[str],
    known_lib_methods: set[str],
    strict_conventions: bool = False,
) -> tuple[list[str], list[str], int, int]:
    added_fixtures: list[str] = []
    added_methods: list[str] = []
    total_found = 0
    skipped_existing = 0

    for idx, raw_code in enumerate(blocks, start=1):
        cleaned = re.sub(r"^\s*#\s*FILE:.*\n", "", raw_code, count=1)
        code = textwrap.dedent(cleaned)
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
                added_fixtures.append(fixture_src)
                existing_names.add(node.name)
                continue

            if node.name.startswith("test_"):
                body_src = "\n".join(lines[node.lineno - 1 : node.end_lineno or len(lines)])
                if "scraper_run" in node.name or "/api/scraper/run" in body_src:
                    print(f"[INFO] Skipped prohibited live scraper test: {node.name}")
                    continue
                total_found += 1
                if node.name in existing_names:
                    skipped_existing += 1
                    continue
                dedented = normalize_generated_method(textwrap.dedent(body_src))
                issues = audit_method_conventions(dedented, known_lib_methods)
                if issues:
                    print(f"[WARN] {node.name} flagged by convention check: {', '.join(issues)}")
                    if strict_conventions:
                        continue
                indented = textwrap.indent(dedented, "    ")
                added_methods.append(indented)
                existing_names.add(node.name)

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


def apply_be_tests_to_file(
    qa_repo: Path,
    target_file: Path,
    test_blocks: list[str],
    known_lib_methods: set[str],
    dry_run: bool = False,
    strict_conventions: bool = False,
) -> tuple[bool, str]:
    file_existed = target_file.exists()
    original = target_file.read_text(encoding="utf-8") if file_existed else ""
    existing_names = set(re.findall(r"def ([A-Za-z0-9_]+)\s*\(", original))
    authoritative_import = resolve_authoritative_import(qa_repo, target_file)

    new_fixtures, new_methods, total_found, skipped_existing = extract_fixtures_and_methods_from_blocks(
        test_blocks, existing_names, known_lib_methods, strict_conventions=strict_conventions
    )
    if not new_methods and not new_fixtures:
        if total_found == 0:
            return False, f"No parseable Python test_* methods found in audit output ({len(test_blocks)} code block(s) scanned)."
        return (
            True,
            f"No new Python test methods to append to {target_file} "
            f"({skipped_existing}/{total_found} already present or filtered).",
        )

    if not file_existed:
        fixture_section = ("\n\n".join(new_fixtures) + "\n\n\n") if new_fixtures else ""
        updated = (
            "import os\n"
            "from typing import Generator\n"
            "import pytest\n"
            "from requests import codes\n"
            f"{authoritative_import}\n\n"
            'BASE_URL = os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")\n\n\n'
            + fixture_section
            + "class TestJobsCoverageExtended:\n"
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
        if new_fixtures and "import pytest" not in updated:
            updated = "import pytest\n" + updated
        if new_fixtures and "Generator" not in updated and any("Generator" in f for f in new_fixtures):
            updated = "from typing import Generator\n" + updated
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

    if dry_run:
        verb = "create" if not file_existed else "update"
        return (
            True,
            f"[DRY-RUN] Would {verb} {target_file} with {len(new_fixtures)} top-level fixture(s) and {len(new_methods)} test(s)",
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

    return True, f"{action} {len(new_fixtures)} top-level fixture(s) and {len(new_methods)} test(s) in {target_file}"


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
        )
        print(msg)
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
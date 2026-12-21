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


DEFAULT_API_LIB_REL = Path("tests") / "jobtracker" / "api" / "lib"
DEFAULT_ENV_VAR = "JOBTRACKER_API_URL"
DEFAULT_API_URL = "http://localhost:8000"


def load_env_file(env_path: Path) -> None:
    """Load environment variables from `.env` without overriding existing ones.

    Args:
        env_path (Path): Path to the `.env` file.
    """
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
    """Fetch sorted OpenAPI path keys from a running FastAPI endpoint.

    Args:
        openapi_url (str): Full URL to `openapi.json`.
    """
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
    """Collect a capped snapshot of repository files under `root`.

    Args:
        root (Path): Directory to scan.
        max_files (int): Maximum number of files to read. Defaults to 12.
        max_chars_per_file (int): Maximum characters per file before truncation. Defaults to 12000.
        max_total_chars (int): Maximum total characters across all files. Defaults to 45000.
        include_exts (tuple[str, ...]): File extensions to include.
    """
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


def collect_be_master_snapshot(
    be_repo: Path,
    branch: str = "master",
    max_files: int = 16,
    max_chars_per_file: int = 14000,
    max_total_chars: int = 55000,
    include_exts: tuple[str, ...] = (".py", ".sql", ".md", ".json"),
) -> tuple[str, list[str]]:
    """Read backend files from git `branch` and extract FastAPI routes.

    Args:
        be_repo (Path): Path to the backend repository.
        branch (str): Git branch or ref to inspect. Defaults to "master".
        max_files (int): Maximum number of files to read. Defaults to 16.
        max_chars_per_file (int): Maximum characters per file. Defaults to 14000.
        max_total_chars (int): Maximum total characters in the snapshot. Defaults to 55000.
        include_exts (tuple[str, ...]): File extensions to collect.
    """
    routes: list[str] = []
    if not be_repo.exists():
        return f"(Backend repo not found: {be_repo})", routes

    ls_res = subprocess.run(
        ["git", "-C", str(be_repo), "ls-tree", "-r", "--name-only", branch],
        capture_output=True,
        text=True,
    )
    if ls_res.returncode != 0:
        snap = collect_files_snapshot(
            be_repo,
            max_files=max_files,
            max_chars_per_file=max_chars_per_file,
            max_total_chars=max_total_chars,
            include_exts=include_exts,
        )
        routes = extract_fastapi_routes_from_snapshot(snap)
        return f"(git ref `{branch}` unavailable; using working tree)\n\n{snap}", routes

    skip_prefixes = (".venv/", "venv/", "__pycache__/", "node_modules/", "dist/", "build/")
    files = [
        line.strip()
        for line in ls_res.stdout.splitlines()
        if line.strip()
        and not line.strip().startswith(skip_prefixes)
        and Path(line.strip()).suffix.lower() in include_exts
    ]

    chunks: list[str] = []
    total_chars = 0
    count = 0
    for rel in sorted(files):
        if count >= max_files or total_chars >= max_total_chars:
            break
        show_res = subprocess.run(
            ["git", "-C", str(be_repo), "show", f"{branch}:{rel}"],
            capture_output=True,
            text=True,
        )
        if show_res.returncode != 0:
            continue
        content = show_res.stdout
        cap = 20000 if Path(rel).name == "server.py" else max_chars_per_file
        if len(content) > cap:
            content = content[:cap] + "\n... (truncated)"

        block = f"### File (`{branch}`): `{rel}`\n```python\n{content}\n```\n"
        if total_chars + len(block) > max_total_chars:
            break
        chunks.append(block)
        total_chars += len(block)
        count += 1

    snapshot = "\n".join(chunks) if chunks else f"(No files readable on `{branch}`)"
    routes = extract_fastapi_routes_from_snapshot(snapshot)
    return snapshot, routes


def extract_fastapi_routes_from_snapshot(snapshot: str) -> list[str]:
    """Extract sorted `METHOD /path` entries from FastAPI route decorators.

    Args:
        snapshot (str): Backend source text containing FastAPI route decorators.
    """
    found: set[str] = set()
    pattern = re.compile(
        r"""@(?:app|router)\.(get|post|put|patch|delete|options|head)\(\s*["']([^"']+)["']""",
        flags=re.IGNORECASE,
    )
    for match in pattern.finditer(snapshot):
        verb = match.group(1).upper()
        path = match.group(2).strip()
        found.add(f"{verb} {path}")
    return sorted(found)


def fetch_be_dev_inventory(be_repo: Path, branch: str = "master") -> dict[str, list[str]]:
    """Query `be_dev_agent` for backend endpoints and recent changes, with a git fallback.

    Args:
        be_repo (Path): Path to the backend repository.
        branch (str): Git branch to inspect. Defaults to "master".
    """
    try:
        import be_dev_agent

        if hasattr(be_dev_agent, "get_endpoint_inventory"):
            return be_dev_agent.get_endpoint_inventory(be_repo=be_repo, branch=branch)
    except Exception as exc:
        print(f"[INFO] be_dev_agent handoff unavailable ({exc}); falling back to git snapshot.")

    _, routes = collect_be_master_snapshot(be_repo, branch=branch)
    return {"routes": routes, "recent_changes": []}


def find_uncovered_endpoints(
    dev_routes: list[str],
    existing_qa_snapshot: str,
    lib_sources: str,
) -> list[str]:
    """Identify backend routes reported by `be_dev_agent` that lack references in QA code.

    Args:
        dev_routes (list[str]): Route strings reported by `be_dev_agent`.
        existing_qa_snapshot (str): Snapshot text of existing QA test files.
        lib_sources (str): Snapshot text of existing API library files.
    """
    combined = f"{lib_sources}\n{existing_qa_snapshot}".lower()
    uncovered: list[str] = []
    for route in dev_routes:
        path_part = route.split()[-1].strip().lower()
        base_segment = re.sub(r"/\{[^}]+\}", "", path_part).rstrip("/")
        if path_part not in combined and (not base_segment or base_segment not in combined):
            uncovered.append(route)
    return uncovered


def read_optional_file(path: Path) -> str:
    """Read a file if it exists, otherwise return a placeholder message.

    Args:
        path (Path): Target file path.
    """
    if not path.exists():
        return f"(Not found: {path})"
    return path.read_text(encoding="utf-8", errors="ignore")


def target_file_stem(target_file: Path) -> str:
    """Return the normalized resource stem for a test file.

    Args:
        target_file (Path): Target test file path.
    """
    stem = target_file.stem.lower()
    if stem.startswith("test_"):
        stem = stem[len("test_") :]
    stem = re.sub(r"[^a-z0-9]+", "_", stem).strip("_")
    return stem or "tests"


def derive_test_class_name(target_file: Path) -> str:
    """Return `Test<Filename>` from a target test file.

    Args:
        target_file (Path): Target test file path.
    """
    stem = target_file_stem(target_file)
    pascal = "".join(part.capitalize() for part in stem.split("_") if part)
    return f"Test{pascal or 'Tests'}"


def _slugify_snake(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    return re.sub(r"_+", "_", cleaned)


def infer_method_name_from_body(body_src: str) -> str:
    """Best-effort inference of the API library method called inside a test body.

    Args:
        body_src (str): Test method source code.
    """
    match = re.search(
        r"\b(?:jobs|jobs_client|client|buckets|api_client|items|collections|bins)\.([a-zA-Z_][a-zA-Z0-9_]*)\s*\(",
        body_src,
    )
    if match:
        return match.group(1)
    return "api"


def normalize_test_method_name(raw_name: str, body_src: str, file_stem: str) -> str:
    """Normalize a test name to `test_<filename>_<Method>_<name_of_test>`.

    Args:
        raw_name (str): Original test function/method name.
        body_src (str): Test body source used for method inference.
        file_stem (str): Normalized resource stem from the target filename.
    """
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


def load_api_lib_sources(
    qa_repo: Path,
    api_lib_rel: Path = DEFAULT_API_LIB_REL,
) -> tuple[str, dict[str, set[str]], list[str]]:
    """Scan all library files in the target API lib directory.

    Args:
        qa_repo (Path): QA repository root.
        api_lib_rel (Path): Relative path to API library modules.
    """
    lib_dir = qa_repo / api_lib_rel
    if not lib_dir.exists():
        return f"({api_lib_rel.as_posix()} not found)", {}, []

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
                    init_sig = "(session)"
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
        return f"(No .py library files found in {api_lib_rel.as_posix()})", {}, []
    return "\n\n".join(chunks), methods_by_file, import_hints


def resolve_authoritative_import(
    qa_repo: Path,
    target_file: Path,
    api_lib_rel: Path = DEFAULT_API_LIB_REL,
) -> str:
    """Resolve the exact library import line from the existing test file or `api/lib`.

    Args:
        qa_repo (Path): QA repository root.
        target_file (Path): Target test file.
        api_lib_rel (Path): Relative path to API library modules.
    """
    if target_file.exists():
        existing_src = target_file.read_text(encoding="utf-8", errors="ignore")
        match = re.search(
            r"^(?:from\s+tests\.[A-Za-z0-9_]+(?:\.api)?\.lib\.[A-Za-z0-9_]+\s+import\s+[A-Za-z0-9_,\s]+|import\s+tests\.[A-Za-z0-9_]+(?:\.api)?\.lib\.[A-Za-z0-9_]+)",
            existing_src,
            flags=re.MULTILINE,
        )
        if match:
            return match.group(0).strip()

    _, _, import_hints = load_api_lib_sources(qa_repo, api_lib_rel=api_lib_rel)
    for hint in import_hints:
        m = re.search(r"`(from\s+[^\s`]+\s+import\s+[^\s`]+)`", hint)
        if m:
            return m.group(1)

    module_prefix = api_lib_rel.as_posix().replace("/", ".")
    stem = target_file_stem(target_file)
    cls = "".join(p.capitalize() for p in stem.split("_") if p) or "ApiClient"
    return f"from {module_prefix}.{stem} import {cls}"


def _extract_library_class_name(authoritative_import: str, file_stem: str) -> str:
    m = re.search(r"\bimport\s+([A-Za-z0-9_]+)", authoritative_import)
    if m:
        return m.group(1)
    return "".join(p.capitalize() for p in file_stem.split("_") if p) or "ApiClient"


def _resolve_create_delete_methods(
    file_stem: str, known_lib_methods: set[str] | None = None
) -> tuple[str, str, str]:
    """Resolve `(fixture_name, create_method_name, delete_method_name)` without stuttering."""
    singular = file_stem[:-1] if file_stem.endswith("s") and len(file_stem) > 1 else file_stem
    methods = known_lib_methods or set()

    create_fn = (
        f"create_{singular}"
        if f"create_{singular}" in methods
        else ("create" if "create" in methods else f"create_{singular}")
    )
    delete_fn = (
        f"delete_{singular}"
        if f"delete_{singular}" in methods
        else ("delete" if "delete" in methods else f"delete_{singular}")
    )
    fixture_name = f"create_{singular}"
    return fixture_name, create_fn, delete_fn


def _fixture_has_lifecycle(fixture_src: str) -> bool:
    """Return True if a fixture creates a resource, yields it, and performs cleanup."""
    try:
        tree = ast.parse(textwrap.dedent(fixture_src))
    except SyntaxError:
        return False
    has_yield = any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(tree))
    has_try_finally = any(isinstance(n, ast.Try) and bool(n.finalbody) for n in ast.walk(tree))
    has_delete_call = bool(re.search(r"\b(?:delete|delete_[a-z0-9_]+)\s*\(", fixture_src))
    return has_yield and (has_try_finally or has_delete_call)


def _ensure_fixture_docstring(fixture_src: str, fixture_name: str, file_stem: str) -> str:
    """Ensure a fixture has a short summary + yield description docstring."""
    singular = file_stem[:-1] if file_stem.endswith("s") and len(file_stem) > 1 else file_stem
    default_doc = (
        f"Create a test {singular} in new_jobs_found, clean it up after test execution, "
        f"and yield the full created object."
    )
    dedented = textwrap.dedent(fixture_src)
    try:
        tree = ast.parse(dedented)
    except SyntaxError:
        return fixture_src
    if not tree.body or not isinstance(tree.body[0], ast.FunctionDef):
        return fixture_src
    fn = tree.body[0]
    existing = (ast.get_docstring(fn, clean=True) or "").strip()
    lines = dedented.splitlines()
    if existing:
        doc_start = fn.body[0].lineno - 1
        doc_end = fn.body[0].end_lineno or (doc_start + 1)
        summary = existing.splitlines()[0].strip()
        if "object" not in summary.lower() and "yield" not in summary.lower():
            summary = f"{summary.rstrip('.')} and yields the full created object."
        new_doc = f'    """{summary}"""'
        return "\n".join(lines[:doc_start] + [new_doc] + lines[doc_end:])

    insert_at = fn.body[0].lineno - 1 if fn.body else len(lines)
    return "\n".join(lines[:insert_at] + [f'    """{default_doc}"""'] + lines[insert_at:])


def _build_default_lifecycle_fixture(
    authoritative_import: str,
    file_stem: str,
    known_lib_methods: set[str] | None = None,
) -> str:
    """Build a `create_<singular>` fixture that creates, yields, and deletes in `finally`."""
    cls_name = _extract_library_class_name(authoritative_import, file_stem)
    singular = file_stem[:-1] if file_stem.endswith("s") and len(file_stem) > 1 else file_stem
    fixture_name, create_fn, delete_fn = _resolve_create_delete_methods(file_stem, known_lib_methods)

    return textwrap.dedent(
        f"""\
        @pytest.fixture
        def {fixture_name}(session):
            \"\"\"Create a test {singular} in new_jobs_found, clean it up after test execution, and yield the full created object.\"\"\"
            client = {cls_name}(session)
            res = client.{create_fn}(table_name="new_jobs_found", company="Fixture Corp", position="Tester")
            job_id = res.get("id") if isinstance(res, dict) else None
            created_obj = {{
                "id": job_id,
                "table_name": "new_jobs_found",
                "company": "Fixture Corp",
                "position": "Tester",
            }}
            try:
                yield created_obj
            finally:
                if job_id:
                    client.{delete_fn}(table_name="new_jobs_found", job_id=job_id)"""
    )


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
    """Create `conftest_path` if missing, or append only fixtures not already defined."""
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
    env_var: str = DEFAULT_ENV_VAR,
    default_url: str = DEFAULT_API_URL,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Ensure global `tests/conftest.py` has `session` and project `api/conftest.py` has `api_base_url`.

    Args:
        qa_repo (Path): QA repository root.
        target_file (Path): Target API test file.
        env_var (str): Environment variable name for the base URL.
        default_url (str): Fallback base URL.
        dry_run (bool): Preview changes without writing files. Defaults to False.
    """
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

    project_fixtures = {
        "api_base_url": (
            ["import os", "import pytest"],
            f"""
            @pytest.fixture(scope="session")
            def api_base_url() -> str:
                \"\"\"Base URL for {project_name} API tests.\"\"\"
                return os.getenv("{env_var}", "{default_url}").rstrip("/")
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
    api_lib_rel: Path = DEFAULT_API_LIB_REL,
    be_branch: str = "master",
) -> str:
    """Build the BE QA audit prompt using `be_dev_agent` endpoint inventory and diffs.

    Args:
        repo (str): Backend repository identifier.
        be_repo (Path): Path to the backend repository.
        qa_repo (Path): Path to the QA repository root.
        tests_subdir (str): Subdirectory containing API tests.
        openapi_url (str): OpenAPI schema URL.
        architect_doc_rel (str): Relative path to the QA Architect prompt doc.
        authoritative_import (str): Exact import line required in generated tests.
        target_file (Path): Target test file path.
        api_lib_rel (Path): Relative path to API library files.
        be_branch (str): Backend git branch to inspect. Defaults to "master".
    """
    openapi_paths = get_openapi_paths(openapi_url)
    master_doc = read_optional_file(qa_repo / "agents" / "prompts" / "qa_master.md")
    architect_doc = read_optional_file(qa_repo / architect_doc_rel)
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    inventory_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_inventory.json")
    placement_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_placement_plan.json")
    context_doc = read_optional_file(qa_repo / "agents" / "projects" / "jobtracker.md")
    lib_sources, _, import_hints = load_api_lib_sources(qa_repo, api_lib_rel=api_lib_rel)
    hints_text = "\n".join(import_hints) if import_hints else "(No classes detected)"
    file_stem = target_file_stem(target_file)
    singular = file_stem[:-1] if file_stem.endswith("s") and len(file_stem) > 1 else file_stem
    class_name = derive_test_class_name(target_file)

    be_snapshot, _ = collect_be_master_snapshot(
        be_repo,
        branch=be_branch,
        max_files=16,
        max_chars_per_file=14000,
        max_total_chars=55000,
    )
    dev_inventory = fetch_be_dev_inventory(be_repo, branch=be_branch)
    be_routes = dev_inventory.get("routes", [])
    recent_changes = dev_inventory.get("recent_changes", [])
    qa_snapshot = collect_files_snapshot(
        qa_repo / tests_subdir,
        max_files=12,
        max_chars_per_file=6000,
        max_total_chars=25000,
    )
    uncovered_routes = find_uncovered_endpoints(be_routes, qa_snapshot, lib_sources)
    routes_text = "\n".join(f"- `{r}`" for r in be_routes) if be_routes else "(None detected)"
    uncovered_text = (
        "\n".join(f"- `{r}`" for r in uncovered_routes)
        if uncovered_routes
        else "(All reported routes appear referenced)"
    )
    changes_text = (
        "\n".join(f"- {c}" for c in recent_changes)
        if recent_changes
        else "(None reported)"
    )

    parts = [
        "# Role: BE QA Agent\n\n",
        f"Audit FastAPI endpoints on `{repo}` (`{be_branch}` branch), OpenAPI paths, and DB behaviors against `{tests_subdir}`.\n\n",
        f"Repository: {repo} (branch: `{be_branch}`)\n",
        f"OpenAPI Paths Available: {openapi_paths}\n\n",
        "## Backend Master Routes Detected\n",
        routes_text,
        "\n\n## Uncovered Endpoints (from `be_dev_agent` vs. QA Suite)\n",
        uncovered_text,
        "\n\n## Recent BE Changes (from `be_dev_agent`)\n",
        changes_text,
        "\n\n## Required Output Structure\n",
        "1. Coverage Matrix (Endpoint / Behavior | Existing Test | Missing Cases | Priority)\n",
        "2. Missing Test Specs (follow suite_placement_plan: update_existing | append | create_new_file)\n",
        "3. Testability Notes & Risks\n\n",
        "## Hard Convention Enforcement (Overrides Generic Pytest Habits)\n",
        "- Follow **QA Architect Agent** and **Repository Conventions (`agents/CONVENTIONS.md`)** verbatim.\n",
        f"- Identify EVERY endpoint on `{be_branch}` that is missing from `{api_lib_rel.as_posix()}/*.py` or `{tests_subdir}`, and add both the OOP library method AND positive/negative tests (bad payload + bad ID/path param).\n",
        f"- Use this EXACT import in test files: `{authoritative_import}`.\n",
        "- Library constructors MUST take ONLY `session`—NEVER accept `base_url` in `__init__` or pass `base_url` / `api_base_url` when instantiating library classes in tests or fixtures.\n",
        f"- ALL API library classes in `{api_lib_rel.as_posix()}/*.py` MUST:\n",
        "  * Set `self.base_url = os.getenv(\"JOBTRACKER_API_URL\", \"http://localhost:8000\").rstrip(\"/\") + \"/api/<resource>\"` (e.g. `/api/jobs`) in `__init__`.\n",
        "  * Expose EXACTLY ONE `@property def status_code(self) -> int | None` returning `self._status_code`.\n",
        "  * Use `self.base_url` everywhere (NEVER `BASE_URL`) and `self.session.<verb>(...)`.\n",
        "  * Omit `payload` completely on GET methods.\n",
        "  * Keep explicit domain arguments on mutating methods AND include `payload: dict | None = None` as a fallback override, building the JSON body from those explicit arguments inside the method when `payload is None`.\n",
        "  * Record `self._status_code = req.status_code`, return `req.json()` on success (`codes.ok` / `codes.created`), and return `req` (`Response`) on non-success status codes.\n",
        "  * Include a docstring with a non-empty summary line (including on `__init__`) and an `Args:` section with concrete examples and defaults (no `Returns:` section).\n",
        "- NEVER put `import` / `from ... import` statements inside a fixture or test function.\n",
        f"- Module-level `@pytest.fixture` functions MUST NEVER take `self`, emit AT MOST ONE fixture named `create_{singular}` (never `create_create_*`), create a record via the API library, build/yield the full created object dict, delete it in `try`/`finally` teardown, and have a short summary docstring.\n",
        "- EVERY `test_*` method MUST have a clear one-line docstring describing what behavior it verifies AND MUST assert on `requests.codes` constants (`codes.created`, `codes.ok`, `codes.bad_request`, `codes.not_found`).\n",
        "- Do NOT annotate pytest fixture parameters like `session` with `Session`, `requests.Session`, or `Any` (use plain `session`).\n",
        "- Always use `@pytest.fixture` (NEVER bare `@fixture`).\n",
        f"- Name the test class EXACTLY `{class_name}`.\n",
        f"- Name EVERY test method `test_{file_stem}_<Method>_<short_description>`.\n",
        '- Do NOT generate any live `POST /api/scraper/run` test.\n\n',
        "## Verified Library Imports & Constructors\n",
        hints_text,
        f"\n\n## Authoritative Existing Libraries (`{api_lib_rel.as_posix()}/`)\n",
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
        f"\n## Backend Implementation (`{be_branch}` branch)\n",
        be_snapshot,
        "\n## Existing QA Tests\n",
        qa_snapshot,
    ]
    return "".join(parts)


def call_gemini_llm(prompt: str) -> str:
    """Call Gemini `generateContent` and return the combined text response.

    Args:
        prompt (str): Prompt text sent to the model.
    """
    raw_key = os.getenv("GEMINI_API_KEY", "")
    api_key = raw_key.strip().strip('"').strip("'").strip("[]")
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY in your environment or .env file to run this agent.")

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip().strip('"').strip("'")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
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
    """Extract fenced Python blocks from Markdown text.

    Args:
        markdown (str): Markdown text containing fenced code blocks.
    """
    return re.findall(r"```(?:python|py)\s*\n(.*?)```", markdown, flags=re.DOTALL | re.IGNORECASE)


def split_library_and_test_blocks(
    markdown: str,
    api_lib_rel: Path = DEFAULT_API_LIB_REL,
    target_file: Path | None = None,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Split fenced Python blocks into `(library_blocks, test_blocks)`.

    Args:
        markdown (str): Markdown text containing fenced Python blocks.
        api_lib_rel (Path): Relative path to API library files.
        target_file (Path | None): Optional target test file used for default naming.
    """
    lib_blocks: list[tuple[str, str]] = []
    test_blocks: list[str] = []
    lib_prefix = api_lib_rel.as_posix().rstrip("/") + "/"
    default_stem = target_file_stem(target_file) if target_file else "jobs"
    default_lib_file = f"{lib_prefix}{default_stem}.py"

    for block in extract_python_blocks(markdown):
        stripped = block.strip()
        if not stripped:
            continue
        first_line = stripped.splitlines()[0]
        m = re.match(
            r"^\s*#\s*FILE:\s*[`\"']?(.+?)[`\"']?\s*$",
            first_line,
            flags=re.IGNORECASE,
        )
        if m:
            file_rel = m.group(1).replace("\\", "/").lstrip("./")
            if file_rel.startswith("tests/jobtracker/lib/"):
                file_rel = file_rel.replace("tests/jobtracker/lib/", lib_prefix, 1)
            elif file_rel.startswith("lib/"):
                file_rel = lib_prefix + file_rel[len("lib/") :]

            if "api/lib/" in file_rel or file_rel.startswith(lib_prefix):
                lib_blocks.append((file_rel, block))
                continue

        if re.search(
            r"^\s*class\s+(?:Jobs|JobsClient|ApiClient)\b",
            stripped,
            flags=re.MULTILINE,
        ):
            lib_blocks.append((default_lib_file, block))
            continue

        test_blocks.append(block)

    return lib_blocks, test_blocks


def call_qa_architect_review(
    qa_repo: Path,
    be_repo: Path,
    architect_doc_rel: str,
    audit_markdown: str,
    target_file: Path,
    authoritative_import: str,
    api_lib_rel: Path = DEFAULT_API_LIB_REL,
    be_branch: str = "master",
) -> str:
    """Run the second-pass QA Architect review to enforce OOP library and test rules.

    Args:
        qa_repo (Path): QA repository root.
        be_repo (Path): Backend repository path.
        architect_doc_rel (str): Relative path to QA Architect instructions.
        audit_markdown (str): Initial BE QA audit output.
        target_file (Path): Target test file.
        authoritative_import (str): Exact library import required in tests.
        api_lib_rel (Path): Relative path to API library files.
        be_branch (str): Backend git branch to inspect. Defaults to "master".
    """
    blocks = extract_python_blocks(audit_markdown)
    if not blocks:
        return audit_markdown

    architect_doc = read_optional_file(qa_repo / architect_doc_rel)
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    lib_sources, methods_by_file, import_hints = load_api_lib_sources(qa_repo, api_lib_rel=api_lib_rel)
    hints_text = "\n".join(import_hints) if import_hints else "(No classes detected)"
    existing_target = read_optional_file(target_file) if target_file.exists() else "(Target file does not exist yet)"
    lib_list = ", ".join(methods_by_file.keys()) or f"{api_lib_rel.as_posix()}/"
    file_stem = target_file_stem(target_file)
    singular = file_stem[:-1] if file_stem.endswith("s") and len(file_stem) > 1 else file_stem
    class_name = derive_test_class_name(target_file)
    dev_inventory = fetch_be_dev_inventory(be_repo, branch=be_branch)
    be_routes = dev_inventory.get("routes", [])
    routes_text = "\n".join(f"- `{r}`" for r in be_routes) if be_routes else "(None detected)"

    raw_tests = "\n\n".join(f"```python\n{b.strip()}\n```" for b in blocks)

    review_prompt = (
        "# Role: QA Architect Agent (Library-First, Fixture & OOP Gatekeeper)\n\n"
        f"ALL API libraries live in `{api_lib_rel.as_posix()}/` (existing files: {lib_list}).\n"
        f"Use this EXACT import line: `{authoritative_import}`.\n"
        f"Use this EXACT class name: `{class_name}`.\n"
        f"Name EVERY test method `test_{file_stem}_<Method>_<name_of_test>`.\n\n"
        f"## Backend `{be_branch}` Routes to Cover\n{routes_text}\n\n"
        "## Verified Library Imports & Constructors\n"
        f"{hints_text}\n\n"
        "## Output Format (EXACTLY up to two fenced python blocks)\n"
        f"- ALWAYS output a FIRST fenced `python` block whose very first line is `# FILE: {api_lib_rel.as_posix()}/{file_stem}.py` with runnable methods covering ALL `{be_branch}` endpoints:\n"
        f"  * `__init__(self, session)` takes ONLY `session` and sets `self.base_url = os.getenv(\"JOBTRACKER_API_URL\", \"http://localhost:8000\").rstrip(\"/\") + \"/api/{file_stem}\"`. \n"
        "  * Expose EXACTLY ONE `@property def status_code(self) -> int | None` returning `self._status_code`.\n"
        "  * Mutating methods MUST keep their explicit domain arguments plus `payload: dict | None = None`, and construct the request body from those explicit arguments inside the method when `payload is None`.\n"
        "  * Every method (including `__init__`) has a non-empty summary docstring and `Args:` with examples and defaults (no `Returns:`).\n"
        f"- SECOND block: `# FILE: {target_file.as_posix()}` with:\n"
        f"  * AT MOST ONE module-level `@pytest.fixture` function named `create_{singular}` (never `create_create_*`, NO `self`, NO inline `import` statements). That fixture MUST create a record via the API library, build/yield the full created object dict, delete it in `try`/`finally` teardown, and have a short summary docstring.\n"
        f"  * Class `{class_name}` where EVERY `test_*` method has a clear one-line docstring describing what it verifies AND asserts `codes.created`, `codes.ok`, `codes.bad_request`, or `codes.not_found`.\n\n"
        "## Hard Rules\n"
        "1. NEVER hardcode `/api/...` strings or call `requests.*` inside test methods.\n"
        "2. NEVER pass `base_url` or `api_base_url` when constructing library classes.\n"
        "3. In tests, library calls return `dict` on success and `Response` on errors; assert `status_code` against `codes.created` / `codes.ok` / `codes.bad_request` / `codes.not_found`.\n"
        "4. Include negative tests for bad payloads and bad IDs / invalid path params in the URL for every endpoint unless already present.\n"
        "5. Do NOT annotate `session` parameters with `Session`, `requests.Session`, or `Any`. Module-level fixtures MUST NOT take `self`.\n"
        "6. Always use UPPERCASE `requests.codes` constants in tests.\n\n"
        f"## QA Architect Spec (`{architect_doc_rel}`)\n{architect_doc}\n\n"
        f"## Conventions\n{conventions_doc}\n\n"
        f"## Existing Libraries\n{lib_sources}\n\n"
        f"## Existing Target File\n```python\n{existing_target[:8000]}\n```\n\n"
        f"## Draft Tests\n{raw_tests}\n"
    )

    print(f"Running QA Architect review & rewrite pass (targeting {api_lib_rel.as_posix()}, branch {be_branch})...")
    reviewed = call_gemini_llm(review_prompt)
    if extract_python_blocks(reviewed):
        return reviewed
    return audit_markdown


def _repair_indentation_heuristically(source: str) -> str:
    """Best-effort deterministic fix for tabs, trailing spaces, and minor indent drift."""
    normalized = source.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    lines = [line.rstrip() for line in normalized.splitlines()]
    lines = [
        line
        for line in lines
        if not re.match(r"^\s*```(?:python|py)?\s*$", line, flags=re.IGNORECASE)
    ]

    candidate_lines = list(lines)
    for _ in range(len(candidate_lines) + 1):
        candidate = "\n".join(candidate_lines) + "\n"
        try:
            ast.parse(candidate)
            return candidate
        except IndentationError as exc:
            lineno = exc.lineno or 1
            idx = max(0, min(lineno - 1, len(candidate_lines) - 1))
            line = candidate_lines[idx]
            stripped = line.lstrip(" ")
            if not stripped:
                candidate_lines[idx] = ""
                continue

            prev_indent = 0
            for j in range(idx - 1, -1, -1):
                if candidate_lines[j].strip():
                    prev_indent = len(candidate_lines[j]) - len(candidate_lines[j].lstrip(" "))
                    prev_stripped = candidate_lines[j].lstrip(" ")
                    if prev_stripped.endswith(":") and not stripped.startswith(
                        ("elif ", "else:", "except", "finally:")
                    ):
                        prev_indent += 4
                    break

            candidate_lines[idx] = (" " * prev_indent) + stripped
        except SyntaxError:
            break

    return "\n".join(candidate_lines) + "\n"


def _repair_missing_colons(source: str) -> str:
    """Fix common missing trailing colons on compound Python statements."""
    block_starters = (
        r"^(?P<indent>[ ]*)(?:"
        r"def\s+[A-Za-z0-9_]+\s*\(.*\)(?:\s*->\s*[^:]+)?|"
        r"async\s+def\s+[A-Za-z0-9_]+\s*\(.*\)(?:\s*->\s*[^:]+)?|"
        r"class\s+[A-Za-z0-9_]+(?:\([^)]*\))?|"
        r"if\s+.+|elif\s+.+|else|"
        r"for\s+.+\s+in\s+.+|while\s+.+|"
        r"try|except(?:\s+.+)?|finally|with\s+.+"
        r")$"
    )
    fixed_lines: list[str] = []
    for line in source.splitlines():
        stripped = line.strip()
        if (
            stripped
            and not stripped.startswith("#")
            and not stripped.endswith((":", "\\", ",", "(", "[", "{"))
            and re.match(block_starters, line)
        ):
            line = f"{line}:"
        fixed_lines.append(line)
    return "\n".join(fixed_lines) + ("\n" if source.endswith("\n") else "")


def _llm_repair_python_source(source: str, error_msg: str, context_label: str) -> str | None:
    """Use Gemini as a fallback to fix stubborn SyntaxError / IndentationError in generated code."""
    if not os.getenv("GEMINI_API_KEY", "").strip():
        return None

    prompt = (
        "You are a Python syntax repair tool.\n"
        f"Fix the IndentationError/SyntaxError in `{context_label}` while preserving all logic, "
        "docstrings, imports, and method signatures.\n"
        f"Compiler/Parser error:\n{error_msg}\n\n"
        "Return ONLY raw valid Python code with NO markdown fences and NO explanation.\n\n"
        f"{source}"
    )
    try:
        repaired = call_gemini_llm(prompt)
    except Exception as exc:
        print(f"[WARN] LLM syntax repair failed for {context_label}: {exc}")
        return None

    blocks = extract_python_blocks(repaired)
    candidate = blocks[0] if blocks else repaired
    candidate = textwrap.dedent(candidate).strip() + "\n"
    try:
        ast.parse(candidate)
        return candidate
    except SyntaxError:
        return None


def repair_python_source(
    source: str,
    context_label: str,
    allow_llm: bool = True,
    enabled: bool = True,
) -> tuple[str, bool]:
    """Ensure Python source parses via AST and auto-fix indent/syntax errors if enabled.

    Args:
        source (str): Candidate Python source code.
        context_label (str): Label for logging repair actions.
        allow_llm (bool): Allow LLM fallback repair. Defaults to True.
        enabled (bool): Enable auto-repair. Defaults to True.
    """
    current = source.replace("\r\n", "\n").replace("\r", "\n")
    try:
        ast.parse(current)
        return current, True
    except SyntaxError as first_exc:
        if not enabled:
            return current, False
        last_exc = first_exc

    current = _repair_indentation_heuristically(current)
    try:
        ast.parse(current)
        print(f"[INFO] Auto-fixed indentation/syntax in {context_label}.")
        return current, True
    except SyntaxError as exc:
        last_exc = exc

    current = _repair_missing_colons(current)
    try:
        ast.parse(current)
        print(f"[INFO] Auto-fixed missing colons in {context_label}.")
        return current, True
    except SyntaxError as exc:
        last_exc = exc

    if allow_llm:
        err_detail = f"{type(last_exc).__name__}: {last_exc.msg} (line {last_exc.lineno})"
        repaired = _llm_repair_python_source(current, err_detail, context_label)
        if repaired:
            print(f"[INFO] LLM auto-repaired syntax in {context_label}.")
            return repaired, True

    return current, False


def _describe_arg(name: str, method_name: str) -> str:
    """Return a concise description of what a library method argument does, with examples."""
    clean = name.lstrip("*")
    descriptions = {
        "session": "Shared HTTP session used for API requests",
        "table_name": "Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted')",
        "job_id": "Identifier of the job application record (e.g. 1 or 'abc-123')",
        "row_id": "Row identifier in the target table (e.g. '1')",
        "company": "Company name for the job application (e.g. 'Acme Corp')",
        "position": "Role or job title for the application (e.g. 'Senior SDET')",
        "date_applied": "Date the application was submitted (e.g. '2026-12-20')",
        "wfh": "Work-from-home or remote work arrangement (e.g. 'Remote', 'Hybrid')",
        "notes": "Free-form notes for the job entry",
        "job_link": "URL pointing to the job posting",
        "unemployment": "Whether the application is tracked for unemployment",
        "source_table": "Source job bucket table name (e.g. 'new_jobs_found')",
        "target_table": "Destination job bucket table name (e.g. 'applied', 'accepted')",
        "job_ids": "List of job identifiers to operate on",
        "ids": "List of record IDs to delete in bulk",
        "payload": "Raw request body dictionary overriding individual fields",
    }
    if clean in descriptions:
        return descriptions[clean]
    readable = clean.replace("_", " ")
    return f"{readable.capitalize()} for `{method_name}`"


def _default_summary_for_method(name: str) -> str:
    """Return a sensible fallback summary line when a method lacks a description."""
    fallbacks = {
        "__init__": "Initialize the API client with a shared HTTP session.",
        "get_all_jobs": "Retrieve all tracked job applications across all tables.",
        "get_jobs_by_table": "Retrieve job applications belonging to a specific table.",
        "create_job": "Create a new job application record in the target table.",
        "update_job": "Update an existing job application record.",
        "delete_job": "Delete a job application record by ID.",
        "bulk_delete_jobs": "Delete multiple job application records in one request.",
        "move_job": "Move a job application record to another table.",
    }
    return fallbacks.get(name, f"Execute `{name}` against the API.")


def _default_test_description(method_name: str) -> str:
    """Generate a readable one-line test description from a `test_*` method name."""
    cleaned = method_name[5:] if method_name.startswith("test_") else method_name
    parts = [p for p in cleaned.split("_") if p]
    if parts and parts[0] in ("jobs", "buckets", "api", "collections", "items", "bins"):
        parts = parts[1:]
    readable = " ".join(parts).strip() or "API behavior"
    return f"Verify {readable}."


def _ensure_test_docstring(dedented: str, method_name: str) -> str:
    """Always ensure a test method has a concise one-line description docstring."""
    try:
        tree = ast.parse(dedented)
    except SyntaxError:
        return dedented
    if not tree.body or not isinstance(tree.body[0], ast.FunctionDef):
        return dedented
    fn = tree.body[0]
    existing = (ast.get_docstring(fn, clean=True) or "").strip()
    summary = existing.splitlines()[0].strip() if existing else _default_test_description(method_name)
    if not summary.endswith("."):
        summary += "."
    doc_line = f'    """{summary}"""'
    lines = dedented.splitlines()
    has_doc = (
        bool(fn.body)
        and isinstance(fn.body[0], ast.Expr)
        and isinstance(fn.body[0].value, ast.Constant)
        and isinstance(fn.body[0].value.value, str)
    )
    if has_doc:
        doc_start = fn.body[0].lineno - 1
        doc_end = fn.body[0].end_lineno or (doc_start + 1)
        return "\n".join(lines[:doc_start] + [doc_line] + lines[doc_end:])
    insert_at = fn.body[0].lineno - 1 if fn.body else len(lines)
    return "\n".join(lines[:insert_at] + [doc_line] + lines[insert_at:])


def _infer_expected_status_code(method_src: str, method_name: str) -> str:
    """Infer the expected `requests.codes` constant for a test method."""
    lower = f"{method_name} {method_src}".lower()
    if any(tok in lower for tok in ("invalid", "bad_payload", "missing", "malformed", "400", "bad_request")):
        return "codes.bad_request"
    if any(tok in lower for tok in ("not_found", "nonexistent", "missing_id", "bad_id", "404")):
        return "codes.not_found"
    if "create" in method_name.lower() or re.search(r"\bcreate(?:_job)?\s*\(", method_src):
        return "codes.created"
    return "codes.ok"


def _ensure_status_code_assertions(dedented: str, method_name: str) -> str:
    """Ensure every test method asserts on `requests.codes`."""
    if re.search(r"\bcodes\.(?:ok|created|bad_request|not_found)\b", dedented):
        return dedented
    try:
        tree = ast.parse(dedented)
    except SyntaxError:
        return dedented
    if not tree.body or not isinstance(tree.body[0], ast.FunctionDef):
        return dedented

    expected_code = _infer_expected_status_code(dedented, method_name)
    client_match = re.search(
        r"\b(jobs|jobs_client|client|buckets|api_client|items|collections|bins)\s*=\s*[A-Za-z0-9_]+\(",
        dedented,
    )
    client_var = client_match.group(1) if client_match else None
    has_resp_var = bool(re.search(r"\bresp\s*=", dedented))

    if client_var and not has_resp_var:
        assert_line = f"    assert {client_var}.status_code == {expected_code}"
    elif has_resp_var:
        assert_line = f"    assert resp.status_code == {expected_code}"
    else:
        assert_line = f"    assert status_code == {expected_code}"

    lines = dedented.splitlines()
    return "\n".join(lines + [assert_line])


def _canonical_method_signature(method_name: str, existing_params: str) -> str | None:
    """Restore explicit domain arguments on known mutating library methods."""
    canonical = {
        "create_job": (
            "self, table_name: str, company: str = '', position: str = '', "
            "date_applied: str | None = None, wfh: str | None = None, "
            "notes: str | None = None, job_link: str | None = None, "
            "unemployment: bool = False, payload: dict | None = None"
        ),
        "update_job": (
            "self, table_name: str, job_id: int | str, company: str | None = None, "
            "position: str | None = None, date_applied: str | None = None, "
            "wfh: str | None = None, notes: str | None = None, "
            "job_link: str | None = None, unemployment: bool | None = None, "
            "payload: dict | None = None"
        ),
        "move_job": (
            "self, source_table: str, target_table: str, job_id: int | str, "
            "company: str | None = None, position: str | None = None, "
            "unemployment: bool | None = None, payload: dict | None = None"
        ),
        "bulk_delete_jobs": (
            "self, table_name: str, ids: list[int | str] | None = None, "
            "payload: dict | None = None"
        ),
    }
    if method_name not in canonical:
        return None
    if "payload" in existing_params and len([p for p in existing_params.split(",") if p.strip()]) >= 3:
        return None
    return canonical[method_name]


def _ensure_payload_builder_in_method(snippet: str) -> str:
    """Ensure mutating methods build `body` from explicit arguments when `payload is None`."""
    dedented = textwrap.dedent(snippet)
    try:
        tree = ast.parse(dedented)
    except SyntaxError:
        return snippet
    if not tree.body or not isinstance(tree.body[0], ast.FunctionDef):
        return snippet
    fn = tree.body[0]
    param_names = [a.arg for a in fn.args.args if a.arg not in ("self", "payload")]
    if "payload" not in [a.arg for a in fn.args.args] or not param_names:
        return snippet
    if "body =" in dedented or "payload is None" in dedented:
        return snippet

    field_names = [
        p for p in param_names if p not in ("table_name", "source_table", "target_table", "job_id")
    ]
    if not field_names:
        return snippet

    builder_lines = [
        "if payload is None:",
        "    body = {",
        *[f'        "{f}": {f},' for f in field_names],
        "    }",
        "    payload = {k: v for k, v in body.items() if v is not None}",
    ]
    lines = dedented.splitlines()
    insert_at = 1
    if (
        len(fn.body) > 0
        and isinstance(fn.body[0], ast.Expr)
        and isinstance(fn.body[0].value, ast.Constant)
        and isinstance(fn.body[0].value.value, str)
    ):
        insert_at = fn.body[0].end_lineno or 1
    indented_builder = [f"    {l}" for l in builder_lines]
    updated = "\n".join(lines[:insert_at] + indented_builder + lines[insert_at:])
    return textwrap.indent(updated, "    ") if snippet.startswith("    ") else updated


def _ensure_method_docstring(snippet: str) -> str:
    """Ensure a method docstring has a non-empty summary and `Args:` with defaults."""
    dedented = textwrap.dedent(snippet)
    try:
        tree = ast.parse(dedented)
    except SyntaxError:
        return snippet

    if not tree.body or not isinstance(tree.body[0], ast.FunctionDef):
        return snippet

    fn = tree.body[0]
    args_with_defaults: list[tuple[str, str, str | None]] = []

    pos_args = list(fn.args.posonlyargs) + list(fn.args.args)
    num_pos_defaults = len(fn.args.defaults)
    pos_default_start = len(pos_args) - num_pos_defaults

    for idx, arg in enumerate(pos_args):
        if arg.arg == "self":
            continue
        ann = ast.unparse(arg.annotation) if arg.annotation else "Any"
        default_str: str | None = None
        if idx >= pos_default_start:
            default_node = fn.args.defaults[idx - pos_default_start]
            default_str = ast.unparse(default_node)
        args_with_defaults.append((arg.arg, ann, default_str))

    for arg, default_node in zip(fn.args.kwonlyargs, fn.args.kw_defaults):
        ann = ast.unparse(arg.annotation) if arg.annotation else "Any"
        default_str = ast.unparse(default_node) if default_node is not None else None
        args_with_defaults.append((arg.arg, ann, default_str))

    if fn.args.kwarg:
        ann = ast.unparse(fn.args.kwarg.annotation) if fn.args.kwarg.annotation else "Any"
        args_with_defaults.append((f"**{fn.args.kwarg.arg}", ann, None))

    existing_doc = (ast.get_docstring(fn, clean=True) or "").strip()
    first_line = existing_doc.splitlines()[0].strip() if existing_doc else ""
    summary = first_line if first_line else _default_summary_for_method(fn.name)
    if not summary.endswith("."):
        summary += "."

    doc_lines = [summary]
    if args_with_defaults:
        doc_lines.append("")
        doc_lines.append("Args:")
        for name, ann, default_str in args_with_defaults:
            role = _describe_arg(name, fn.name)
            if default_str is not None:
                default_label = "None" if default_str == "None" else default_str
                doc_lines.append(f"    {name} ({ann}): {role}. Defaults to {default_label}.")
            else:
                doc_lines.append(f"    {name} ({ann}): {role}. No default (required).")

    doc_block = "\n".join(
        [f'"""{doc_lines[0]}']
        + [f"    {line}" if line else "" for line in doc_lines[1:]]
        + ['    """']
    )
    lines = dedented.splitlines()

    has_docstring = (
        bool(fn.body)
        and isinstance(fn.body[0], ast.Expr)
        and isinstance(fn.body[0].value, ast.Constant)
        and isinstance(fn.body[0].value.value, str)
    )

    if has_docstring:
        doc_start = fn.body[0].lineno - 1
        doc_end = fn.body[0].end_lineno or (doc_start + 1)
        new_lines = lines[:doc_start] + [f"    {doc_block}"] + lines[doc_end:]
    else:
        insert_at = fn.body[0].lineno - 1 if fn.body else len(lines)
        new_lines = lines[:insert_at] + [f"    {doc_block}"] + lines[insert_at:]

    updated = "\n".join(new_lines)
    return textwrap.indent(updated, "    ") if snippet.startswith("    ") else updated


def _ensure_all_methods_have_short_description(source: str) -> str:
    """Ensure every method/function in a Python file has a concise summary docstring."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source

    lines = source.splitlines()
    edits: list[tuple[int, int, str]] = []

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        existing = (ast.get_docstring(node, clean=True) or "").strip()
        if existing:
            continue
        if node.name.startswith("test_"):
            summary = _default_test_description(node.name)
        else:
            summary = _default_summary_for_method(node.name)
        if not summary.endswith("."):
            summary += "."
        indent = " " * (node.col_offset + 4)
        insert_line = node.body[0].lineno - 1 if node.body else (node.end_lineno or node.lineno)
        edits.append((insert_line, insert_line, f'{indent}"""{summary}"""'))

    if not edits:
        return source

    updated = list(lines)
    for start, end, doc in sorted(edits, key=lambda e: e[0], reverse=True):
        updated[start:end] = [doc]
    return "\n".join(updated).rstrip() + "\n"


def _normalize_library_snippet(snippet: str) -> str:
    """Fix common LLM mistakes inside library methods: `BASE_URL`, raw `requests.*`, GET payloads."""
    fixed = re.sub(r"\{BASE_URL\}", "{self.base_url}", snippet)
    fixed = re.sub(r"\bBASE_URL\b", "self.base_url", fixed)
    fixed = re.sub(
        r"\brequests\.(get|post|put|patch|delete|head|options)\(",
        r"self.session.\1(",
        fixed,
    )

    def _rewrite_def(match: re.Match[str]) -> str:
        name = match.group(1)
        params = match.group(2)
        ann = match.group(3) or ""
        if name.startswith("get_"):
            cleaned_params = [
                p.strip()
                for p in params.split(",")
                if p.strip() and not re.match(r"^payload\b", p.strip())
            ]
            return f"def {name}({', '.join(cleaned_params)}){ann}:"
        restored = _canonical_method_signature(name, params)
        if restored:
            return f"def {name}({restored}){ann}:"
        return match.group(0)

    fixed = re.sub(
        r"^def\s+([A-Za-z0-9_]+)\(([^)]*)\)(\s*->\s*[^:]+)?:",
        _rewrite_def,
        fixed,
        flags=re.MULTILINE,
    )

    fixed = _ensure_payload_builder_in_method(fixed)
    fixed = re.sub(r"\bcodes\.OK\b", "codes.ok", fixed)
    fixed = re.sub(r"\bcodes\.CREATED\b", "codes.created", fixed)

    return _ensure_method_docstring(fixed)


def _sanitize_library_source(source: str) -> str:
    """Final safety sweep so library files never contain stray `BASE_URL` or duplicate `status_code`."""
    cleaned = re.sub(r"\{BASE_URL\}", "{self.base_url}", source)
    cleaned = re.sub(r"\bBASE_URL\b", "self.base_url", cleaned)
    try:
        tree = ast.parse(cleaned)
    except SyntaxError:
        return cleaned

    lines = cleaned.splitlines()
    drop_ranges: list[tuple[int, int]] = []
    seen_status_code = False

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "status_code":
                if seen_status_code:
                    start = min([item.lineno] + [d.lineno for d in item.decorator_list]) - 1
                    end = item.end_lineno or len(lines)
                    drop_ranges.append((start, end))
                else:
                    seen_status_code = True

    if not drop_ranges:
        return _ensure_all_methods_have_short_description(cleaned)

    kept = list(lines)
    for start, end in sorted(drop_ranges, reverse=True):
        del kept[start:end]
    return _ensure_all_methods_have_short_description("\n".join(kept).rstrip() + "\n")


def _replace_or_append_class_methods(
    original: str,
    method_snippets_dedented: dict[str, str],
) -> tuple[str, int, int]:
    """Replace existing methods in the first class (if changed) and append new ones."""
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
        indented_new = textwrap.indent(textwrap.dedent(new_src).strip("\n"), "    ")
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


def _scaffold_library_file(
    target_lib: Path,
    snippets_by_name: dict[str, str],
    env_var: str = DEFAULT_ENV_VAR,
    default_url: str = DEFAULT_API_URL,
) -> str:
    """Create a new API library class file when the target library does not exist."""
    stem = target_lib.stem.lower()
    class_name = "".join(part.capitalize() for part in stem.split("_") if part) or "ApiClient"
    resource_slug = stem.replace("_", "-")
    raw_init = textwrap.dedent(
        f"""\
        def __init__(self, session) -> None:
            self.session = session
            self.base_url = os.getenv("{env_var}", "{default_url}").rstrip("/") + "/api/{resource_slug}"
            self._status_code: int | None = None
            self._job_id: int | str | None = None
        """
    )
    documented_init = textwrap.dedent(_ensure_method_docstring(raw_init)).strip("\n")
    init_block = textwrap.indent(documented_init, "    ")

    status_prop = textwrap.indent(
        textwrap.dedent(
            '''\
            @property
            def status_code(self) -> int | None:
                """HTTP status code recorded from the most recent request."""
                return self._status_code'''
        ),
        "    ",
    )

    filtered_snippets = {k: v for k, v in snippets_by_name.items() if k != "status_code"}
    method_blocks: list[str] = []
    for src in filtered_snippets.values():
        dedented = textwrap.dedent(src).strip("\n")
        method_blocks.append(textwrap.indent(dedented, "    "))

    body = "\n\n".join([init_block, status_prop] + method_blocks)
    raw_source = f"import os\n\n\nclass {class_name}:\n{body}\n"
    return _sanitize_library_source(_ensure_library_imports(raw_source))


def apply_library_methods(
    qa_repo: Path,
    lib_blocks: list[tuple[str, str]],
    dry_run: bool = False,
    auto_repair: bool = True,
    env_var: str = DEFAULT_ENV_VAR,
    default_url: str = DEFAULT_API_URL,
) -> tuple[bool, str, set[str]]:
    """Create or update API library files with normalized methods.

    Args:
        qa_repo (Path): QA repository root.
        lib_blocks (list[tuple[str, str]]): `(relative_path, code)` library blocks.
        dry_run (bool): Preview changes without writing files. Defaults to False.
        auto_repair (bool): Attempt syntax/indent repair on invalid blocks. Defaults to True.
        env_var (str): Environment variable name for the base URL.
        default_url (str): Fallback base URL.
    """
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
            repaired_code, ok_repair = repair_python_source(
                code, f"lib_block_{idx}", allow_llm=not dry_run, enabled=auto_repair
            )
            if not ok_repair:
                preview = "\n".join(code.splitlines()[:8])
                print(f"[WARN] Skipped library block #{idx} due to SyntaxError: {exc}\n{preview}")
                continue
            code = repaired_code
            tree = ast.parse(code)

        lines = code.splitlines()
        snippets_by_name: dict[str, str] = {}
        class_nodes = [n for n in tree.body if isinstance(n, ast.ClassDef)]

        if class_nodes:
            for cls in class_nodes:
                for node in cls.body:
                    if isinstance(node, ast.FunctionDef) and not node.name.startswith("__"):
                        if node.name == "status_code":
                            continue
                        snippet = textwrap.dedent(
                            "\n".join(lines[node.lineno - 1 : node.end_lineno or len(lines)])
                        )
                        snippets_by_name[node.name] = _normalize_library_snippet(snippet)
                        handled_methods.add(node.name)
        else:
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and not node.name.startswith("__"):
                    if node.name == "status_code":
                        continue
                    snippet = textwrap.dedent(
                        "\n".join(lines[node.lineno - 1 : node.end_lineno or len(lines)])
                    )
                    snippets_by_name[node.name] = _normalize_library_snippet(snippet)
                    handled_methods.add(node.name)

        rel_name = target_lib.relative_to(qa_repo).as_posix()

        if not file_existed:
            updated = _scaffold_library_file(
                target_lib, snippets_by_name, env_var=env_var, default_url=default_url
            )
            updated, valid = repair_python_source(
                updated, rel_name, allow_llm=not dry_run, enabled=auto_repair
            )
            if not valid:
                return False, f"AST/syntax repair failed for {rel_name}", set()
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

        if not snippets_by_name:
            messages.append(f"No library methods in block #{idx}.")
            continue

        original = target_lib.read_text(encoding="utf-8")
        try:
            updated, replaced, appended = _replace_or_append_class_methods(original, snippets_by_name)
            updated = _sanitize_library_source(_ensure_library_imports(updated))
        except SyntaxError as exc:
            messages.append(f"[WARN] Could not parse {target_lib.name} for method update: {exc}")
            continue

        updated, valid = repair_python_source(
            updated, rel_name, allow_llm=not dry_run, enabled=auto_repair
        )
        if not valid:
            return False, f"AST/syntax repair failed for {rel_name}", set()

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
    """Remove unused pure/non-call local variable assignments inside a test method.

    Args:
        method_src (str): Dedented test method source code.
    """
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


def _strip_fixture_self(params: str) -> str:
    """Strip accidental `self` and session type annotations from module-level fixtures."""
    cleaned = _strip_session_annotations(params)
    if not cleaned.strip():
        return ""
    parts = [p.strip() for p in cleaned.split(",") if p.strip() and p.strip() != "self"]
    return ", ".join(parts)


def _strip_inline_imports(source: str) -> str:
    """Remove import / from-import lines inside fixture or test bodies."""
    kept: list[str] = []
    for line in source.splitlines():
        if re.match(r"^\s*(?:from\s+\S+\s+import\s+.+|import\s+.+)\s*$", line):
            continue
        kept.append(line)
    return "\n".join(kept)


def sanitize_undefined_generators(source: str) -> str:
    """Replace unimported `gen_company()` / `gen_job_title()` calls with literals.

    Args:
        source (str): Python source code to sanitize.
    """
    replacements = {
        r"\bgen_company\(\)": '"QA Test Corp"',
        r"\bgen_job_title\(\)": '"QA Automation Engineer"',
    }
    cleaned = source
    for pattern, literal in replacements.items():
        cleaned = re.sub(pattern, literal, cleaned)
    return cleaned


def normalize_generated_method(dedented: str, raw_name: str, file_stem: str) -> str:
    """Normalize a generated test method's signature, docstring, and assertions.

    Args:
        dedented (str): Dedented test method source code.
        raw_name (str): Original test method name.
        file_stem (str): Normalized resource stem from the target filename.
    """
    dedented = sanitize_undefined_generators(dedented)
    dedented = _strip_inline_imports(dedented)
    dedented = re.sub(
        r'^[ \t]*(?:session\s*=\s*requests\.Session\(\)|client\s*=\s*httpx\.Client\([^\n]*\)|client\.close\(\)|base_url\s*=\s*os\.getenv\([^\n]+\))[ \t]*\n',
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
    cleaned = _ensure_test_docstring(cleaned, normalized_name)
    cleaned = _ensure_status_code_assertions(cleaned, normalized_name)
    return strip_unused_test_variables(cleaned)


def audit_method_conventions(method_src: str, known_lib_methods: set[str]) -> list[str]:
    """Check a test method for convention violations and return issue labels.

    Args:
        method_src (str): Dedented test method source code.
        known_lib_methods (set[str]): Verified library method names.
    """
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
    if not re.search(r"\bcodes\.(?:ok|created|bad_request|not_found)\b", method_src):
        issues.append("missing requests.codes assertion")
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
    authoritative_import: str = "",
    strict_conventions: bool = False,
    allow_duplicate_names: bool = False,
) -> tuple[list[str], list[str], int, int]:
    """Extract normalized fixtures and `test_*` methods from generated Python blocks.

    Args:
        blocks (list[str]): Python code blocks.
        existing_names (set[str]): Existing symbol names (mutated in place).
        existing_fingerprints (set[str]): Existing AST fingerprints (mutated in place).
        known_lib_methods (set[str]): Verified library method names.
        file_stem (str): Normalized resource stem.
        authoritative_import (str): Library import line for fallback fixtures.
        strict_conventions (bool): Skip methods flagged by convention checks. Defaults to False.
        allow_duplicate_names (bool): Suffix duplicate names instead of skipping. Defaults to False.
    """
    candidate_fixtures: list[tuple[str, str]] = []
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
                if node.name in existing_names or node.name == "session":
                    continue
                dec_start = min(d.lineno for d in node.decorator_list) - 1
                end = node.end_lineno or len(lines)
                fixture_src = _strip_inline_imports(textwrap.dedent("\n".join(lines[dec_start:end])))
                fixture_lines = fixture_src.splitlines()
                if fixture_lines:
                    fixture_lines[0] = re.sub(r"^\s*@fixture\b", "@pytest.fixture", fixture_lines[0])
                for i, line in enumerate(fixture_lines):
                    if line.startswith("def "):
                        fixture_lines[i] = re.sub(
                            r"^(def\s+[A-Za-z0-9_]+)\(([^)]*)\)",
                            lambda m: f"{m.group(1)}({_strip_fixture_self(m.group(2))})",
                            line,
                        )
                        break
                candidate_fixtures.append((node.name, "\n".join(fixture_lines)))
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

    added_fixtures: list[str] = []
    fixture_name, _, _ = _resolve_create_delete_methods(file_stem, known_lib_methods)

    if candidate_fixtures:
        lifecycle_matches = [
            (name, src) for name, src in candidate_fixtures if _fixture_has_lifecycle(src)
        ]
        if lifecycle_matches:
            _, chosen_src = lifecycle_matches[0]
            renamed = re.sub(
                r"^(def\s+)[A-Za-z0-9_]+(\()",
                rf"\g<1>{fixture_name}\2",
                chosen_src,
                count=1,
                flags=re.MULTILINE,
            )
            documented = _ensure_fixture_docstring(renamed, fixture_name, file_stem)
            added_fixtures.append(documented)
            existing_names.add(fixture_name)
        elif authoritative_import and added_methods and fixture_name not in existing_names:
            fallback_src = _build_default_lifecycle_fixture(
                authoritative_import, file_stem, known_lib_methods=known_lib_methods
            )
            added_fixtures.append(fallback_src)
            existing_names.add(fixture_name)
            print(f"[INFO] Synthesized lifecycle fixture `{fixture_name}` (create + yield + teardown).")

    return added_fixtures, added_methods, total_found, skipped_existing


def insert_fixtures_at_top(source: str, fixtures: list[str]) -> str:
    """Insert module-level fixtures before the test class definition.

    Args:
        source (str): Existing Python file source.
        fixtures (list[str]): Fixture code blocks to insert.
    """
    if not fixtures:
        return source
    fixture_block = "\n\n" + "\n\n".join(fixtures) + "\n\n"
    match = re.search(r"^class\s+", source, flags=re.MULTILINE)
    if match:
        idx = match.start()
        return source[:idx].rstrip() + fixture_block + source[idx:]
    return source.rstrip() + fixture_block


def optimize_file_imports(source: str) -> str:
    """Remove unused imports and group stdlib, third-party, and local imports.

    Args:
        source (str): Python file source code.
    """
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
    api_lib_rel: Path = DEFAULT_API_LIB_REL,
    default_url: str = DEFAULT_API_URL,
    dry_run: bool = False,
    strict_conventions: bool = False,
    allow_duplicate_names: bool = False,
    auto_repair: bool = True,
) -> tuple[bool, str]:
    """Create or update a backend API test file with normalized fixtures and tests.

    Args:
        qa_repo (Path): QA repository root.
        target_file (Path): Destination test file path.
        test_blocks (list[str]): Generated Python test blocks.
        known_lib_methods (set[str]): Verified library method names.
        api_lib_rel (Path): Relative path to API library files.
        default_url (str): Fallback API base URL.
        dry_run (bool): Preview changes without writing files. Defaults to False.
        strict_conventions (bool): Skip methods flagged by convention checks. Defaults to False.
        allow_duplicate_names (bool): Suffix duplicate test names. Defaults to False.
        auto_repair (bool): Enable AST/syntax auto-repair. Defaults to True.
    """
    file_existed = target_file.exists()
    original = target_file.read_text(encoding="utf-8") if file_existed else ""
    existing_names = set(re.findall(r"def ([A-Za-z0-9_]+)\s*\(", original))
    existing_fingerprints = _extract_existing_fingerprints(original)
    authoritative_import = resolve_authoritative_import(qa_repo, target_file, api_lib_rel=api_lib_rel)
    file_stem = target_file_stem(target_file)
    class_name = derive_test_class_name(target_file)

    new_fixtures, new_methods, total_found, skipped_existing = extract_fixtures_and_methods_from_blocks(
        test_blocks,
        existing_names,
        existing_fingerprints,
        known_lib_methods,
        file_stem=file_stem,
        authoritative_import=authoritative_import,
        strict_conventions=strict_conventions,
        allow_duplicate_names=allow_duplicate_names,
    )

    if new_methods and not any(_fixture_has_lifecycle(f) for f in new_fixtures):
        fixture_name, _, _ = _resolve_create_delete_methods(file_stem, known_lib_methods)
        if fixture_name not in existing_names:
            lifecycle_fixture = _build_default_lifecycle_fixture(
                authoritative_import,
                file_stem,
                known_lib_methods=known_lib_methods,
            )
            new_fixtures = [lifecycle_fixture]
            existing_names.add(fixture_name)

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
        base_url_block = f'BASE_URL = "{default_url}"\n\n\n' if needs_base_url else ""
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
            r"^from\s+tests\.[A-Za-z0-9_]+(?:\.api)?\.lib\.[A-Za-z0-9_]+\s+import\s+.*\n",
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

    updated = _ensure_all_methods_have_short_description(updated)
    updated = optimize_file_imports(updated)
    updated, valid = repair_python_source(
        updated, target_file.name, allow_llm=not dry_run, enabled=auto_repair
    )
    if not valid:
        return False, f"AST/syntax repair failed for {target_file}"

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
    """Run the CLI entrypoint for BE QA auditing, Architect review, and test application."""
    parser = argparse.ArgumentParser(description="Backend QA coverage audit agent.")
    parser.add_argument("--repo", default="tgeving/jobtracker-backend")
    parser.add_argument("--be-repo", default="../jobtracker-backend")
    parser.add_argument("--be-branch", default="master")
    parser.add_argument("--qa-repo", default=".")
    parser.add_argument("--tests-subdir", default="tests/jobtracker/api")
    parser.add_argument("--api-lib-rel", default=DEFAULT_API_LIB_REL.as_posix())
    parser.add_argument("--env-var", default=DEFAULT_ENV_VAR)
    parser.add_argument("--default-url", default=DEFAULT_API_URL)
    parser.add_argument("--openapi-url", default="http://localhost:8000/openapi.json")
    parser.add_argument("--architect-doc", default="agents/prompts/qa_architect.md")
    parser.add_argument("--out", default="")
    parser.add_argument("--skip-llm", action="store_true")
    parser.add_argument("--no-architect-review", action="store_true")
    parser.add_argument("--no-auto-repair", action="store_true")
    parser.add_argument("--strict-conventions", action="store_true")
    parser.add_argument("--allow-duplicate-names", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--apply-dry-run", action="store_true")
    parser.add_argument("--target-file", default="tests/jobtracker/api/test_jobs.py")
    args = parser.parse_args()

    qa_repo = Path(args.qa_repo).resolve()
    be_repo = Path(args.be_repo).resolve()
    target_path = (qa_repo / args.target_file).resolve()
    api_lib_rel = Path(args.api_lib_rel)
    load_env_file(qa_repo / ".env")
    _, methods_by_file, _ = load_api_lib_sources(qa_repo, api_lib_rel=api_lib_rel)
    known_lib_methods = set().union(*methods_by_file.values()) if methods_by_file else set()
    authoritative_import = resolve_authoritative_import(qa_repo, target_path, api_lib_rel=api_lib_rel)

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
            api_lib_rel=api_lib_rel,
            be_branch=args.be_branch,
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
                be_repo=be_repo,
                architect_doc_rel=args.architect_doc,
                audit_markdown=markdown,
                target_file=target_path,
                authoritative_import=authoritative_import,
                api_lib_rel=api_lib_rel,
                be_branch=args.be_branch,
            )
            if args.out:
                reviewed_out = Path(args.out).with_name(f"{Path(args.out).stem}_reviewed.md")
                reviewed_out.write_text(tests_markdown, encoding="utf-8")
                print(f"Wrote QA Architect-reviewed output to {reviewed_out}")

        conftest_ok, conftest_msg = ensure_conftest_hierarchy(
            qa_repo=qa_repo,
            target_file=target_path,
            env_var=args.env_var,
            default_url=args.default_url,
            dry_run=args.apply_dry_run,
        )
        if conftest_msg:
            print(conftest_msg)
        if not conftest_ok:
            raise SystemExit(1)

        auto_repair = not args.no_auto_repair
        lib_blocks, test_blocks = split_library_and_test_blocks(
            tests_markdown, api_lib_rel=api_lib_rel, target_file=target_path
        )
        print(f"[DEBUG] Parsed {len(lib_blocks)} library block(s) and {len(test_blocks)} test block(s).")

        if not lib_blocks:
            default_lib_rel = f"{api_lib_rel.as_posix().rstrip('/')}/{target_file_stem(target_path)}.py"
            if not (qa_repo / default_lib_rel).exists():
                lib_blocks = [(default_lib_rel, "")]

        lib_ok, lib_msg, updated_methods = apply_library_methods(
            qa_repo,
            lib_blocks,
            dry_run=args.apply_dry_run,
            auto_repair=auto_repair,
            env_var=args.env_var,
            default_url=args.default_url,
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
            api_lib_rel=api_lib_rel,
            default_url=args.default_url,
            dry_run=args.apply_dry_run,
            strict_conventions=args.strict_conventions,
            allow_duplicate_names=args.allow_duplicate_names,
            auto_repair=auto_repair,
        )
        print(msg)
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
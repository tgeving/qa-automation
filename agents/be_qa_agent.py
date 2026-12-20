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
        val = val.strip().strip('"').strip("'")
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


def build_be_qa_prompt(
    repo: str,
    be_repo: Path,
    qa_repo: Path,
    tests_subdir: str,
    openapi_url: str,
    architect_doc_rel: str,
) -> str:
    openapi_paths = get_openapi_paths(openapi_url)
    master_doc = read_optional_file(qa_repo / "agents" / "prompts" / "qa_master.md")
    architect_doc = read_optional_file(qa_repo / architect_doc_rel)
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    inventory_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_inventory.json")
    placement_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_placement_plan.json")
    context_doc = read_optional_file(qa_repo / "agents" / "projects" / "jobtracker.md")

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
        "## Test Generation Guardrails\n",
        "- STRICTLY follow the patterns, structure, fixtures, imports, naming, and assertions defined in **QA Architect Agent** and **Repository Conventions (`agents/CONVENTIONS.md`)** below.\n",
        "- Match the existing repository test style (e.g., class-based `def test_...(self, ...):` methods vs standalone functions, existing fixtures/clients/constants). Do NOT emit standalone `def test_...():` without `self` if the target file/convention uses test classes.\n",
        "- Never reference undefined constants or helpers (e.g., `VALID_TABLES`) unless they are explicitly defined in the generated snippet or imported from a file visible in the snapshot.\n",
        "- Prefer `append` / `update_existing` into an existing domain test file (such as `tests/jobtracker/api/test_jobs.py` for `/api/jobs/*` endpoints) over `create_new_file` unless `suite_placement_plan.json` explicitly calls for a new file or the scope is genuinely separate.\n",
        "- Always include `import requests` whenever using `requests.Session()`.\n",
        "- Always use UPPERCASE `requests.codes` constants (`codes.OK`, `codes.CREATED`, `codes.BAD_REQUEST`, `codes.UNPROCESSABLE_ENTITY`, `codes.NOT_FOUND`)—never lowercase `codes.ok`.\n",
        "- When checking `/api/jobs/all`, match rows by `(id, table_name, company)`—never `id` alone.\n",
        "- Do NOT call unverified `JobsClient` methods (e.g., `get_all_jobs()`) or assume `.session` / `.base_url` exist unless explicitly shown in the snapshot. Use `requests.Session()` + `BASE_URL` directly for endpoints without a verified helper.\n",
        "- For `/api/jobs/move`, keep invalid-table checks (`400 BAD_REQUEST`) separate from DB `row_id` existence checks (`404 NOT_FOUND`), and always pass `row_id` as a string (`str(job_id)`).\n",
        "- Always clean up created records in `try...finally` blocks (matching across source/target buckets when moves occur).\n",
        '- For `POST /api/scraper/run`, do NOT generate live LinkedIn-hitting regression tests AND do NOT use `monkeypatch.setattr("subprocess.run", ...)` against a live HTTP server (`http://localhost:8000`), because pytest monkeypatching does not affect the separate FastAPI server process. Either mark it as manual/opt-in or explicitly note that mocking `subprocess.run` requires an in-process FastAPI `TestClient`.\n\n',
        "## Reference: QA Master Agent\n",
        master_doc,
        f"\n## Reference: QA Architect Agent (`{architect_doc_rel}`)\n",
        architect_doc,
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
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY in your environment to run this agent.")

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = (
        f"[https://generativelanguage.googleapis.com/v1beta/models/](https://generativelanguage.googleapis.com/v1beta/models/)"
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
    return re.findall(r"```(?:python|py)\s*\n(.*?)```", markdown, flags=re.DOTALL | re.IGNORECASE)


def extract_test_methods_from_blocks(
    blocks: list[str],
    existing_names: set[str],
) -> tuple[list[str], int, int]:
    """Return (added_methods, total_found, skipped_existing)."""
    added_methods: list[str] = []
    total_found = 0
    skipped_existing = 0

    for idx, raw_code in enumerate(blocks, start=1):
        code = textwrap.dedent(raw_code)
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            print(f"[WARN] Skipped Python block #{idx} due to SyntaxError: {exc}")
            continue
        lines = code.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                total_found += 1
                if node.name in existing_names:
                    skipped_existing += 1
                    continue
                start = node.lineno - 1
                end = node.end_lineno or len(lines)
                snippet = "\n".join(lines[start:end])
                dedented = textwrap.dedent(snippet)
                # Ensure methods inserted inside a class accept `self`
                if re.match(r"^def test_[A-Za-z0-9_]+\(\s*\):", dedented):
                    dedented = re.sub(
                        r"^(def test_[A-Za-z0-9_]+\()\s*\):",
                        r"\1self):",
                        dedented,
                        count=1,
                    )
                indented = textwrap.indent(dedented, "    ")
                added_methods.append(indented)
                existing_names.add(node.name)

    return added_methods, total_found, skipped_existing


def apply_be_tests_to_file(
    target_file: Path,
    audit_markdown: str,
    dry_run: bool = False,
) -> tuple[bool, str]:
    file_existed = target_file.exists()
    original = target_file.read_text(encoding="utf-8") if file_existed else ""
    existing_names = set(re.findall(r"def (test_[A-Za-z0-9_]+)\s*\(", original))

    blocks = extract_python_blocks(audit_markdown)
    new_methods, total_found, skipped_existing = extract_test_methods_from_blocks(blocks, existing_names)
    if not new_methods:
        if total_found == 0:
            return False, f"No parseable Python test_* methods found in audit output ({len(blocks)} code block(s) scanned)."
        return (
            True,
            f"No new Python test methods to append to {target_file} "
            f"({skipped_existing}/{total_found} already present).",
        )

    if not file_existed:
        updated = (
            "import os\n"
            "import requests\n"
            "from requests import codes\n\n"
            'BASE_URL = os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")\n\n\n'
            "class TestJobsCoverageExtended:\n"
            + "\n\n".join(new_methods)
            + "\n"
        )
        action = "Created"
    else:
        updated = original
        if "import os" not in updated:
            updated = "import os\n" + updated
        if "import requests" not in updated:
            updated = "import requests\n" + updated
        if "BASE_URL =" not in updated:
            anchor = "from tests.jobtracker.lib.jobs import JobsClient\n"
            base_url_line = 'BASE_URL = os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")\n\n'
            if anchor in updated:
                updated = updated.replace(anchor, anchor + "\n" + base_url_line, 1)
            else:
                updated = base_url_line + updated
        addition = "\n\n" + "\n\n".join(new_methods) + "\n"
        updated = updated.rstrip() + addition
        action = "Appended"

    if dry_run:
        verb = "create" if not file_existed else "append"
        return True, f"[DRY-RUN] Would {verb} {len(new_methods)} test(s) in {target_file}"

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

    return True, f"{action} {len(new_methods)} test(s) in {target_file}"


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
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create or append generated tests into target pytest file.")
    parser.add_argument("--apply-dry-run", action="store_true", help="Preview test changes without modifying files.")
    parser.add_argument("--target-file", default="tests/jobtracker/api/test_jobs.py")
    args = parser.parse_args()

    qa_repo = Path(args.qa_repo).resolve()
    be_repo = Path(args.be_repo).resolve()
    load_env_file(qa_repo / ".env")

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
        target_path = (qa_repo / args.target_file).resolve()
        ok, msg = apply_be_tests_to_file(target_path, markdown, dry_run=args.apply_dry_run)
        print(msg)
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
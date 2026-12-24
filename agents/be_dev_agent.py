import argparse
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.request


def load_env_file(env_path: Path) -> None:
    """Load key=value pairs from .env without overriding existing env vars.

    Args:
        env_path (Path): Path to the `.env` file to read.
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
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def collect_files_snapshot(
    root: Path,
    max_files: int = 16,
    max_chars_per_file: int = 10000,
    max_total_chars: int = 45000,
    include_exts: tuple[str, ...] = (".py", ".ts", ".tsx", ".sql", ".md", ".json"),
) -> str:
    """Collect a capped snapshot of files under root.

    Args:
        root (Path): Directory to scan.
        max_files (int): Maximum number of files to include. Defaults to 16.
        max_chars_per_file (int): Maximum characters per file before truncation. Defaults to 10000.
        max_total_chars (int): Maximum total characters across the snapshot. Defaults to 45000.
        include_exts (tuple[str, ...]): File extensions to collect.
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
        "playwright-report",
        "test-results",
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
        if len(content) > max_chars_per_file:
            content = content[:max_chars_per_file] + "\n... (truncated)"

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
    """Read a file if it exists, otherwise return a placeholder message.

    Args:
        path (Path): Target file path.
    """
    if not path.exists():
        return f"(Not found: {path})"
    return path.read_text(encoding="utf-8", errors="ignore")


def extract_fastapi_routes(snapshot: str) -> list[str]:
    """Extract sorted `METHOD /path` strings from FastAPI route decorators.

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


def get_recent_git_changes(repo_path: Path, branch: str = "master", limit: int = 10) -> list[str]:
    """Return recent commit subjects from a git repository branch.

    Args:
        repo_path (Path): Path to the git repository.
        branch (str): Git branch or ref to read history from. Defaults to "master".
        limit (int): Maximum number of commit lines to return. Defaults to 10.
    """
    if not repo_path.exists():
        return []
    res = subprocess.run(
        ["git", "-C", str(repo_path), "log", branch, f"-n{limit}", "--oneline"],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def get_diff(
    repo_slug: str,
    local_path: str | None = None,
    pr_number: str | None = None,
    subdir: str | None = None,
) -> str:
    """Return a backend diff from a local git repo or GitHub PR diff URL."""
    if local_path:
        changes = get_recent_git_changes(Path(local_path), branch="HEAD", limit=15)
        if changes:
            return "\n".join(changes)
    if pr_number:
        url = f"https://github.com/{repo_slug}/pull/{pr_number}.diff"
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github.v3.diff",
                "User-Agent": "jobtracker-master-dev-agent",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.read().decode("utf-8", errors="ignore")[:20000]
        except Exception:
            return ""
    return ""


def get_openapi_spec() -> str:
    """Return an optional OpenAPI spec snapshot for backend prompt handoffs."""
    return ""


def get_endpoint_inventory(
    be_repo: Path,
    branch: str = "master",
    include_exts: tuple[str, ...] = (".py",),
) -> dict[str, list[str]]:
    """Return FastAPI routes and recent backend changes for QA coverage diffing.

    Args:
        be_repo (Path): Path to the backend repository.
        branch (str): Git branch to inspect. Defaults to "master".
        include_exts (tuple[str, ...]): File extensions to scan for route decorators.
    """
    snapshot = collect_files_snapshot(be_repo, include_exts=include_exts)
    routes = extract_fastapi_routes(snapshot)
    recent_changes = get_recent_git_changes(be_repo, branch=branch)
    return {
        "routes": routes,
        "recent_changes": recent_changes,
    }


def build_dev_qa_prompt(
    repo: str,
    qa_repo: Path,
    tests_subdir: str,
    target_file: str,
) -> str:
    """Build the prompt for auditing QA harness code and fixtures.

    Args:
        repo (str): Repository identifier.
        qa_repo (Path): Path to the QA repository root.
        tests_subdir (str): Subdirectory containing tests to audit.
        target_file (str): Primary target test file path.
    """
    master_doc = read_optional_file(qa_repo / "agents" / "prompts" / "qa_master.md")
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    inventory_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_inventory.json")
    placement_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_placement_plan.json")
    context_doc = read_optional_file(qa_repo / "agents" / "projects" / "jobtracker.md")

    qa_snapshot = collect_files_snapshot(
        qa_repo / tests_subdir,
        max_files=16,
        max_chars_per_file=8000,
        max_total_chars=35000,
    )

    parts = [
        "# Role: Dev QA Agent\n\n",
        f"Audit test harness code, fixtures, clients, and helper utilities for `{repo}` "
        f"in `{tests_subdir}` (primary target: `{target_file}`).\n\n",
        "## Required Output Structure\n",
        "1. Coverage Matrix (Module / Helper | Existing Tests | Missing Cases | Priority)\n",
        "2. Missing Test Specs (follow suite_placement_plan: update_existing | append | create_new_file)\n",
        "3. Testability Notes & Risks\n\n",
        "## Guardrails\n",
        "- Prefer `append` / `update_existing` into existing test modules over creating duplicate files.\n",
        "- Never invent unverified client methods or attributes.\n",
        "- Always clean up created records in `try...finally` blocks.\n\n",
        "## Reference: QA Master Agent\n",
        master_doc,
        "\n## Repository Conventions (`agents/CONVENTIONS.md`)\n",
        conventions_doc,
        "\n## Suite Inventory\n```json\n",
        inventory_doc,
        "\n```\n\n## Suite Placement Plan\n```json\n",
        placement_doc,
        "\n```\n\n## Project Domain Context\n",
        context_doc,
        "\n## Existing QA Suite Snapshot\n",
        qa_snapshot,
    ]
    return "".join(parts)


def call_gemini_llm(prompt: str) -> str:
    """Call Gemini `generateContent` and return the combined text response.

    Args:
        prompt (str): Prompt text sent to the model.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY in your environment or .env file to run this agent.")

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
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
    """Extract fenced Python code blocks from Markdown text.

    Args:
        markdown (str): Markdown output containing fenced code blocks.
    """
    return re.findall(r"```(?:python|py)\s*\n(.*?)```", markdown, flags=re.DOTALL | re.IGNORECASE)


def extract_test_functions(blocks: list[str], existing_names: set[str]) -> list[str]:
    """Extract deduplicated top-level `test_*` functions from Python blocks.

    Args:
        blocks (list[str]): Python code block strings.
        existing_names (set[str]): Set of already-present function names (mutated in place).
    """
    added: list[str] = []
    for code in blocks:
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        lines = code.splitlines()
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                if node.name in existing_names:
                    continue
                start = node.lineno - 1
                end = node.end_lineno or len(lines)
                snippet = "\n".join(lines[start:end]).strip()
                added.append(snippet)
                existing_names.add(node.name)
    return added


def apply_dev_tests_to_file(
    target_file: Path,
    audit_markdown: str,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Create or append extracted `test_*` functions to `target_file` with `py_compile` rollback.

    Args:
        target_file (Path): Destination Python test file.
        audit_markdown (str): Markdown response containing Python test blocks.
        dry_run (bool): Preview changes without writing to disk. Defaults to False.
    """
    file_existed = target_file.exists()
    original = target_file.read_text(encoding="utf-8") if file_existed else ""
    existing_names = set(re.findall(r"def (test_[A-Za-z0-9_]+)\s*\(", original))

    blocks = extract_python_blocks(audit_markdown)
    new_tests = extract_test_functions(blocks, existing_names)
    if not new_tests:
        if file_existed:
            return True, f"No new Python test_* functions to append to {target_file} (all already present)."
        return False, "No Python test_* functions found in audit output to create target file."

    if not file_existed:
        updated = "import pytest\n\n\n" + "\n\n\n".join(new_tests) + "\n"
        action = "Created"
    else:
        updated = original.rstrip() + "\n\n\n" + "\n\n\n".join(new_tests) + "\n"
        action = "Appended"

    if dry_run:
        verb = "create" if not file_existed else "append"
        return True, f"[DRY-RUN] Would {verb} {len(new_tests)} test(s) in {target_file}"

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

    return True, f"{action} {len(new_tests)} test(s) in {target_file}"


def main() -> None:
    """Run the CLI entrypoint for Dev QA auditing and optional test application."""
    parser = argparse.ArgumentParser(description="Dev QA audit and test-application agent.")
    parser.add_argument("--repo", default="tgeving/jobtracker-qa-automation")
    parser.add_argument("--qa-repo", default=".")
    parser.add_argument("--tests-subdir", default="tests/jobtracker")
    parser.add_argument("--target-file", default="tests/jobtracker/api/test_jobs.py")
    parser.add_argument("--out", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create or append generated tests into target file.")
    parser.add_argument("--apply-dry-run", action="store_true", help="Preview test changes without modifying files.")
    args = parser.parse_args()

    qa_repo = Path(args.qa_repo).resolve()
    load_env_file(qa_repo / ".env")

    prompt = build_dev_qa_prompt(
        repo=args.repo,
        qa_repo=qa_repo,
        tests_subdir=args.tests_subdir,
        target_file=args.target_file,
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
        ok, msg = apply_dev_tests_to_file(target_path, markdown, dry_run=args.apply_dry_run)
        print(msg)
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
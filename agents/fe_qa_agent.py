import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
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
    max_chars_per_file: int = 12000,
    max_total_chars: int = 50000,
    include_exts: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".css", ".html", ".json", ".md"),
) -> str:
    """Collect a capped snapshot of source or test files under root.

    Args:
        root (Path): Directory to scan.
        max_files (int): Maximum number of files to include. Defaults to 16.
        max_chars_per_file (int): Maximum characters per file before truncation. Defaults to 12000.
        max_total_chars (int): Maximum total characters across the snapshot. Defaults to 50000.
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
        if path.name in {"package-lock.json", "yarn.lock", "pnpm-lock.yaml"}:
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


def fetch_fe_dev_inventory(fe_repo: Path, branch: str = "master") -> dict[str, list[str]]:
    """Query `fe_dev_agent` for frontend components, test IDs, and recent changes.

    Args:
        fe_repo (Path): Path to the frontend repository.
        branch (str): Git branch to inspect for recent changes. Defaults to "master".
    """
    try:
        import fe_dev_agent

        if hasattr(fe_dev_agent, "get_ui_inventory"):
            return fe_dev_agent.get_ui_inventory(fe_repo=fe_repo, branch=branch)
    except Exception as exc:
        print(f"[INFO] fe_dev_agent handoff unavailable ({exc}); using local snapshot only.")
    return {"components": [], "test_ids": [], "recent_changes": []}


def find_uncovered_ui_items(
    components: list[str],
    test_ids: list[str],
    existing_e2e_snapshot: str,
) -> list[str]:
    """Identify frontend components or `data-testid`s not referenced in Playwright specs.

    Args:
        components (list[str]): Component file paths reported by `fe_dev_agent`.
        test_ids (list[str]): `data-testid` values reported by `fe_dev_agent`.
        existing_e2e_snapshot (str): Snapshot text of existing Playwright `.spec.ts` files.
    """
    lower_snap = existing_e2e_snapshot.lower()
    uncovered: list[str] = []
    for tid in test_ids:
        if tid.lower() not in lower_snap:
            uncovered.append(f"data-testid: `{tid}`")
    for comp in components:
        stem = Path(comp).stem.lower()
        if stem not in lower_snap and stem not in {"main", "index", "app"}:
            uncovered.append(f"component: `{comp}`")
    return uncovered


def build_fe_qa_prompt(
    repo: str,
    fe_repo: Path,
    qa_repo: Path,
    tests_subdir: str,
    app_url: str,
    fe_branch: str = "master",
) -> str:
    """Build the FE QA audit prompt enriched with `fe_dev_agent` inventory diffs.

    Args:
        repo (str): Frontend repository identifier.
        fe_repo (Path): Path to the frontend repository.
        qa_repo (Path): Path to the QA repository root.
        tests_subdir (str): Subdirectory containing Playwright tests.
        app_url (str): Base URL where the frontend app runs.
        fe_branch (str): Git branch inspected by `fe_dev_agent`. Defaults to "master".
    """
    master_doc = read_optional_file(qa_repo / "agents" / "prompts" / "qa_master.md")
    conventions_doc = read_optional_file(qa_repo / "agents" / "CONVENTIONS.md")
    inventory_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_inventory.json")
    placement_doc = read_optional_file(qa_repo / "artifacts" / "jobtracker" / "suite_placement_plan.json")
    context_doc = read_optional_file(qa_repo / "agents" / "projects" / "jobtracker.md")

    fe_snapshot = collect_files_snapshot(
        fe_repo,
        max_files=16,
        max_chars_per_file=12000,
        max_total_chars=50000,
    )
    qa_snapshot = collect_files_snapshot(
        qa_repo / tests_subdir,
        max_files=12,
        max_chars_per_file=8000,
        max_total_chars=30000,
    )

    fe_inventory = fetch_fe_dev_inventory(fe_repo, branch=fe_branch)
    uncovered_ui = find_uncovered_ui_items(
        fe_inventory.get("components", []),
        fe_inventory.get("test_ids", []),
        qa_snapshot,
    )
    uncovered_ui_text = (
        "\n".join(f"- {item}" for item in uncovered_ui)
        if uncovered_ui
        else "(All reported components/test IDs appear referenced)"
    )
    recent_fe_text = (
        "\n".join(f"- {c}" for c in fe_inventory.get("recent_changes", []))
        if fe_inventory.get("recent_changes")
        else "(None reported)"
    )

    parts = [
        "# Role: FE QA Agent (`jobtracker-frontend`)\n\n",
        f"Audit React/Vite/TypeScript components, routes, and UI behaviors for `{repo}` "
        f"(running at `{app_url}`) against the Playwright suite in `{tests_subdir}`.\n\n",
        f"Repository: {repo}\n",
        f"App URL: {app_url}\n\n",
        "## Uncovered UI Surfaces (from `fe_dev_agent` vs. Playwright Suite)\n",
        uncovered_ui_text,
        "\n\n## Recent FE Changes (from `fe_dev_agent`)\n",
        recent_fe_text,
        "\n\n## Required Output Structure\n",
        "1. Coverage Matrix (UI Feature / Flow | Existing Playwright Test | Missing Cases | Priority)\n",
        "2. Missing Test Specs (follow suite_placement_plan: update_existing | append | create_new_file)\n",
        "3. Testability Notes & Risks (missing roles/labels/data-testid, flakiness, state cleanup)\n\n",
        "## Test Generation Guardrails\n",
        "- Prefer `append` / `update_existing` into an existing domain spec file (such as `tests/jobtracker/e2e/jobs.spec.ts` for job, bucket, unemployment, and scraper flows) over `jobTracker.spec.ts` or `create_new_file` unless `suite_placement_plan.json` explicitly calls for another file.\n",
        "- Never duplicate tests already listed in `suite_inventory.json` or visible in the existing `.spec.ts` files.\n",
        "- Use Playwright user-facing locators (`getByRole`, `getByLabel`, `getByPlaceholder`, `getByText`) before CSS/XPath selectors.\n",
        '- Do NOT assume modals have `role="dialog"` unless explicitly rendered in the component snapshot (`AddEditJobModal.tsx` and `RunScraperModal.tsx` use plain `<div>` wrappers). Scope modal locators to the modal heading/form instead, and note adding `role="dialog"` under Testability Notes.\n',
        "- Do NOT use hard sleeps (`page.waitForTimeout(...)`); use web-first assertions (`await expect(locator).toBeVisible()`) and auto-retrying checks.\n",
        "- Match the exact UI copy, button labels, modal fields, and bucket tab names shown in the frontend snapshot and project context.\n",
        "- Any test that creates or mutates job data must wrap cleanup inside a `try { ... } finally { ... }` block so failed assertions never leave stray rows in the shared PostgreSQL DB. For bucket-move tests, re-query the target bucket tab (or check both source and target buckets) in `finally` before deleting.\n",
        "- For the `Run Scraper` modal E2E test, ALWAYS mock `**/api/scraper/run` with `await page.route(...)` so Playwright never launches a live LinkedIn scrape. Assert on the mocked request/response and modal closure (`await expect(heading).not.toBeVisible()`) rather than assuming a success toast/banner is rendered unless visible in `App.tsx`.\n",
        "- Keep TypeScript types strict and avoid assuming unshown Page Object methods exist—only call helpers visible in the snapshot.\n\n",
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
        "\n## Existing Frontend Implementation\n",
        fe_snapshot,
        "\n## Existing Playwright E2E Tests\n",
        qa_snapshot,
    ]
    return "".join(parts)


def call_gemini_llm(prompt: str, max_retries: int = 3, timeout: int = 60) -> str:
    """Call Gemini `generateContent` with exponential backoff on 429/503.

    Args:
        prompt (str): Prompt text sent to the model.
        max_retries (int): Maximum number of attempts on transient HTTP errors.
        timeout (int): Request timeout in seconds.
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

    data: dict = {}
    for attempt in range(max_retries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < max_retries - 1:
                wait = 2**attempt
                print(f"[Gemini] HTTP {e.code}, retrying in {wait}s ({attempt + 1}/{max_retries})...")
                time.sleep(wait)
                continue
            raise

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "\n".join(p.get("text", "") for p in parts if "text" in p).strip()


def extract_ts_blocks(markdown: str) -> list[str]:
    """Extract fenced TypeScript code blocks from Markdown text.

    Args:
        markdown (str): Markdown output containing fenced code blocks.
    """
    return re.findall(r"```(?:typescript|ts)\s*\n(.*?)```", markdown, flags=re.DOTALL | re.IGNORECASE)


def normalize_playwright_test_block(snippet: str) -> str:
    """Ensure a single Playwright `test(...)` block ends cleanly with `});`."""
    cleaned = snippet.strip()
    if not cleaned:
        return cleaned
    if cleaned.endswith("}") and not cleaned.endswith("});"):
        cleaned = cleaned[:-1] + "});"
    elif cleaned.endswith("})") and not cleaned.endswith("});"):
        cleaned = cleaned + ";"
    return cleaned


def extract_playwright_tests(blocks: list[str], existing_titles: set[str]) -> list[str]:
    """Extract deduplicated Playwright `test(...)` blocks from TypeScript snippets.

    Args:
        blocks (list[str]): TypeScript code block strings.
        existing_titles (set[str]): Set of already-present test titles (mutated in place).
    """
    added: list[str] = []
    existing_lower = {t.strip().lower() for t in existing_titles}
    pattern = re.compile(
        r"test\(\s*(['\"])(.*?)\1\s*,\s*async\s*\(\s*\{\s*page\s*\}\s*\)\s*=>\s*\{",
        re.DOTALL,
    )
    for block in blocks:
        for match in pattern.finditer(block):
            title = match.group(2).strip()
            if title.lower() in existing_lower:
                continue
            start = match.start()
            brace_depth = 0
            in_body = False
            end_idx = None
            for i in range(match.end() - 1, len(block)):
                ch = block[i]
                if ch == "{":
                    brace_depth += 1
                    in_body = True
                elif ch == "}":
                    brace_depth -= 1
                    if in_body and brace_depth == 0:
                        tail = block[i + 1 : i + 20]
                        close_match = re.match(r"\s*\)\s*;?", tail)
                        end_idx = i + 1 + close_match.end() if close_match else i + 1
                        break
            if end_idx is not None:
                snippet = normalize_playwright_test_block(block[start:end_idx])
                indented = "\n".join("  " + line if line.strip() else "" for line in snippet.splitlines())
                added.append(indented)
                existing_lower.add(title.lower())
                existing_titles.add(title)
    return added


def run_playwright_list_check(target_file: Path, cwd: Path) -> tuple[bool, str]:
    """Validate Playwright spec syntax via `--list` using a cwd-relative path."""
    npx = shutil.which("npx") or ("npx.cmd" if os.name == "nt" else "npx")
    try:
        rel_target = target_file.resolve().relative_to(cwd.resolve()).as_posix()
    except ValueError:
        rel_target = target_file.resolve().as_posix()

    res = subprocess.run(
        [npx, "playwright", "test", rel_target, "--list"],
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )
    output = (res.stdout or "") + "\n" + (res.stderr or "")
    combined = output.strip()

    if res.returncode != 0:
        return False, combined
    if "Total: 0 tests in 0 files" in combined:
        return False, f"Playwright matched 0 files for '{rel_target}':\n{combined}"
    return True, combined


def repair_missing_test_closings(content: str, error_line: int | None = None) -> tuple[str, bool]:
    """Repair `test(...)` blocks that ended with `}` instead of `});`."""
    lines = content.splitlines()
    changed = False

    if error_line and 1 <= error_line <= len(lines):
        for idx in range(max(0, error_line - 5), min(len(lines), error_line)):
            if lines[idx].strip() == "}" and idx + 1 < len(lines):
                nxt = lines[idx + 1].lstrip()
                if nxt.startswith("test(") or nxt.startswith("test.describe("):
                    lines[idx] = lines[idx].replace("}", "});", 1)
                    changed = True

    for idx in range(len(lines) - 1):
        if lines[idx].strip() == "}" and lines[idx + 1].lstrip().startswith("test("):
            lines[idx] = lines[idx].replace("}", "});", 1)
            changed = True

    trailing = "\n" if content.endswith("\n") else ""
    return ("\n".join(lines) + trailing), changed


def heal_spec_file_if_needed(
    target_file: Path,
    original_content: str,
    file_existed: bool,
    cwd: Path,
    max_attempts: int = 2,
) -> tuple[bool, str]:
    """Run Playwright `--list` gate, auto-repair syntax errors, or roll back."""
    last_output = ""
    for attempt in range(max_attempts + 1):
        ok, output = run_playwright_list_check(target_file, cwd)
        last_output = output
        if ok:
            suffix = f" (self-healed in {attempt} retry)" if attempt else ""
            return True, f"validated {target_file.name} with playwright --list{suffix}"

        line_match = re.search(r":(\d+):\d+", output)
        err_line = int(line_match.group(1)) if line_match else None
        current = target_file.read_text(encoding="utf-8")
        repaired, changed = repair_missing_test_closings(current, err_line)

        if changed and attempt < max_attempts:
            print(f"[SELF-HEAL] Repaired missing `);` near line {err_line} (attempt {attempt + 1})")
            target_file.write_text(repaired, encoding="utf-8")
            continue

        if attempt < max_attempts and os.getenv("GEMINI_API_KEY"):
            patch_prompt = (
                "Fix the TypeScript/Playwright syntax error in this spec file. "
                "Return ONLY the full corrected file inside a ```ts fence.\n\n"
                f"Error:\n{output[-2000:]}\n\nFile:\n{current}"
            )
            try:
                fixed_md = call_gemini_llm(patch_prompt, max_retries=2)
                blocks = extract_ts_blocks(fixed_md)
                if blocks:
                    print(f"[SELF-HEAL] Applied LLM syntax patch (attempt {attempt + 1})")
                    target_file.write_text(blocks[0].strip() + "\n", encoding="utf-8")
                    continue
            except Exception as exc:
                print(f"[SELF-HEAL] LLM syntax patch failed: {exc}")
        break

    if file_existed:
        target_file.write_text(original_content, encoding="utf-8")
    else:
        target_file.unlink(missing_ok=True)
    return False, f"Playwright validation failed; rolled back {target_file}:\n{last_output}"


def apply_fe_tests_to_file(
    target_file: Path,
    audit_markdown: str,
    dry_run: bool = False,
    target_describe: str = "Jobs — AI-Generated Coverage",
    cwd: Path | None = None,
) -> tuple[bool, str]:
    """Create or append Playwright tests in `target_file` with self-healing validation and rollback.

    Args:
        target_file (Path): Destination `.spec.ts` file.
        audit_markdown (str): Markdown response containing TypeScript test blocks.
        dry_run (bool): Preview changes without writing to disk. Defaults to False.
        target_describe (str): Name of the `test.describe` block to append into.
        cwd (Path | None): Working directory for Playwright `--list` and `tsc --noEmit`.
    """
    file_existed = target_file.exists()
    original = target_file.read_text(encoding="utf-8") if file_existed else ""

    existing_titles = {
        m.group(2).strip()
        for m in re.finditer(r"test(?:\.only|\.skip)?\(\s*(['\"`])(.+?)\1", original)
    }

    blocks = extract_ts_blocks(audit_markdown)
    new_tests = extract_playwright_tests(blocks, existing_titles)
    if not new_tests:
        if file_existed:
            return True, f"No new Playwright test(...) blocks to append to {target_file} (all already present)."
        return False, "No Playwright test(...) blocks found in audit output to create target spec."

    new_describe = (
        f"test.describe('{target_describe}', () => {{\n"
        + "\n\n".join(new_tests)
        + "\n});\n"
    )

    if not file_existed:
        updated = "import { test, expect } from '@playwright/test';\n\n" + new_describe
        action = "Created"
    else:
        describe_pattern = re.compile(
            rf"""test\.describe\(\s*(['"`]){re.escape(target_describe)}\1\s*,\s*\(\s*\)\s*=>\s*\{{"""
        )
        match = describe_pattern.search(original)
        if match:
            start_brace = original.find("{", match.start())
            depth = 0
            close_idx = -1
            for i in range(start_brace, len(original)):
                if original[i] == "{":
                    depth += 1
                elif original[i] == "}":
                    depth -= 1
                    if depth == 0:
                        close_idx = i
                        break
            if close_idx == -1:
                return False, f"Could not find closing brace for '{target_describe}' in {target_file}"
            insertion = "\n\n" + "\n\n".join(new_tests) + "\n"
            updated = original[:close_idx].rstrip() + insertion + original[close_idx:]
            action = "Appended"
        else:
            updated = original.rstrip() + "\n\n" + new_describe
            action = "Appended"

    if dry_run:
        verb = "create" if not file_existed else "append"
        return True, f"[DRY-RUN] Would {verb} {len(new_tests)} test(s) in {target_file}"

    target_file.parent.mkdir(parents=True, exist_ok=True)
    target_file.write_text(updated, encoding="utf-8")

    repo_root = (cwd or target_file.parent.parent.parent.parent).resolve()
    ok, heal_msg = heal_spec_file_if_needed(target_file, original, file_existed, cwd=repo_root)
    if not ok:
        return False, heal_msg

    local_tsc = repo_root / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
    if local_tsc.exists():
        tsc_res = subprocess.run(
            [str(local_tsc), "--noEmit"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        if tsc_res.returncode != 0:
            if file_existed:
                target_file.write_text(original, encoding="utf-8")
            else:
                target_file.unlink(missing_ok=True)
            return (
                False,
                f"tsc --noEmit failed; rolled back {target_file}:\n{tsc_res.stdout}\n{tsc_res.stderr}",
            )
        return True, f"{action} {len(new_tests)} test(s) in {target_file} ({heal_msg}, tsc --noEmit passed)"

    return (
        True,
        f"{action} {len(new_tests)} test(s) in {target_file} "
        f"({heal_msg}; skipped tsc --noEmit: TypeScript not installed locally)",
    )


def main() -> None:
    """Run the CLI entrypoint for FE QA auditing and optional test application."""
    parser = argparse.ArgumentParser(description="Frontend QA coverage audit agent.")
    parser.add_argument("--repo", default="tgeving/jobtracker-frontend")
    parser.add_argument("--fe-repo", default="../jobtracker-frontend")
    parser.add_argument("--fe-branch", default="master")
    parser.add_argument("--qa-repo", default=".")
    parser.add_argument("--tests-subdir", default="tests/jobtracker/e2e")
    parser.add_argument("--app-url", default="http://localhost:5173")
    parser.add_argument("--out", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create or append generated tests into target spec file.")
    parser.add_argument("--apply-dry-run", action="store_true", help="Preview test changes without modifying files.")
    parser.add_argument("--target-file", default="tests/jobtracker/e2e/jobs.spec.ts")
    args = parser.parse_args()

    qa_repo = Path(args.qa_repo).resolve()
    fe_repo = Path(args.fe_repo).resolve()
    load_env_file(qa_repo / ".env")

    prompt = build_fe_qa_prompt(
        repo=args.repo,
        fe_repo=fe_repo,
        qa_repo=qa_repo,
        tests_subdir=args.tests_subdir,
        app_url=args.app_url,
        fe_branch=args.fe_branch,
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
        ok, msg = apply_fe_tests_to_file(
            target_path,
            markdown,
            dry_run=args.apply_dry_run,
            cwd=qa_repo,
        )
        print(msg)
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
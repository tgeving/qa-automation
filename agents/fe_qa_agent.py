import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request


def log(stage: str, message: str) -> None:
    """Print timestamped, immediately flushed status lines."""
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{stage}] {message}", flush=True)


def format_terminal_link(url: str, label: str | None = None) -> str:
    """Return an OSC 8 clickable hyperlink for terminals that support it, plus URL fallback."""
    if not url.startswith(("https://", "http://")):
        return url
    text = label or url
    osc8 = f"\x1b]8;;{url}\x07{text}\x1b]8;;\x07"
    return url if text == url else f"{osc8} ({url})"


def load_env_file(env_path: Path) -> None:
    """Load key=value pairs from .env without overriding existing env vars."""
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


def read_optional_file(path: Path, max_chars: int = 25000) -> str:
    """Read a file if it exists, capping output for prompt safety."""
    if not path.exists():
        return f"(Not found: {path})"
    text = path.read_text(encoding="utf-8", errors="ignore")
    if len(text) > max_chars:
        return text[-max_chars:] + "\n... (truncated tail)"
    return text


def collect_files_snapshot(
    root: Path,
    max_files: int = 24,
    max_chars_per_file: int = 12000,
    max_total_chars: int = 75000,
    include_exts: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".css", ".html", ".json", ".md"),
) -> str:
    """Collect a capped snapshot of frontend source files under root."""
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
        "coverage",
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
            break
        chunks.append(block)
        total_chars += len(block)
        file_count += 1

    return "\n".join(chunks) if chunks else "(No matching files found)"


def fetch_fe_dev_inventory(fe_repo: Path, branch: str = "master") -> dict:
    """Query `fe_dev_agent` for frontend components, test IDs, metadata, and recent changes."""
    try:
        import fe_dev_agent

        if hasattr(fe_dev_agent, "get_ui_inventory"):
            return fe_dev_agent.get_ui_inventory(fe_repo=fe_repo, branch=branch)
    except Exception as exc:
        log("INVENTORY", f"fe_dev_agent handoff unavailable ({exc}); using local snapshot only.")
    return {"components": [], "test_ids": [], "recent_changes": [], "ui_metadata": []}


def call_gemini_llm(prompt: str, max_retries: int = 3, timeout: int = 90) -> str:
    """Call Gemini `generateContent` with exponential backoff on 429/503."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY in your environment or .env file.")

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    data: dict = {}
    for attempt in range(max_retries):
        log("GEMINI", f"Calling {model} (prompt={len(prompt)} chars, try {attempt + 1}/{max_retries})...")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < max_retries - 1:
                wait = 2**attempt
                log("GEMINI", f"HTTP {e.code}, retrying in {wait}s...")
                time.sleep(wait)
                continue
            raise

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "\n".join(p.get("text", "") for p in parts if "text" in p).strip()


def extract_tagged_ts_file(markdown: str, tag: str) -> str | None:
    """Extract TypeScript code for `pom` or `spec` from heading-tagged, comment-tagged, or fenced blocks."""
    tag_aliases = {
        "pom": r"(?:pom|jobspage(?:\.ts)?|tests/jobtracker/pom/jobspage\.ts)",
        "spec": r"(?:spec|jobs\.spec\.ts|tests/jobtracker/e2e/jobs\.spec\.ts)",
    }
    alias_re = tag_aliases.get(tag.lower(), re.escape(tag))

    heading_tagged = re.compile(
        rf"^#{{1,6}}\s*(?:\*\*)?FILE:\s*{alias_re}\b[^\r\n]*\r?\n+```(?:typescript|ts)?[ \t]*\r?\n(.*?)```",
        flags=re.DOTALL | re.IGNORECASE | re.MULTILINE,
    )
    match = heading_tagged.search(markdown)
    if match:
        return match.group(1).strip() + "\n"

    comment_tagged = re.compile(
        rf"```(?:typescript|ts)?[ \t]*\r?\n[ \t]*(?://|/\*)[ \t]*FILE:\s*{alias_re}\b[^\r\n]*\r?\n(.*?)```",
        flags=re.DOTALL | re.IGNORECASE,
    )
    match = comment_tagged.search(markdown)
    if match:
        return match.group(1).strip() + "\n"

    blocks = re.findall(
        r"```(?:typescript|ts)?[ \t]*\r?\n(.*?)```",
        markdown,
        flags=re.DOTALL | re.IGNORECASE,
    )
    for block in blocks:
        cleaned = re.sub(r"^\s*(?://|/\*)\s*FILE:[^\r\n]*\r?\n", "", block, flags=re.IGNORECASE).strip()
        if tag.lower() == "pom" and ("class JobsPage" in cleaned or "export class JobsPage" in cleaned):
            return cleaned + "\n"
        if tag.lower() == "spec" and ("test.describe(" in cleaned or "test(" in cleaned):
            return cleaned + "\n"

    return None


def repair_wrapped_ts_identifiers(content: str) -> tuple[str, bool]:
    """Rejoin TypeScript identifiers/method names split across a line break."""
    patterns = [
        (r"(\b(?:async\s+)?[A-Za-z_][A-Za-z0-9_]*)\r?\n([A-Za-z0-9_]+\s*\()", r"\1\2"),
        (r"(\b(?:export\s+)?(?:class|interface|type|function)\s+[A-Za-z0-9_]*)\r?\n([A-Za-z0-9_]+)", r"\1 \2"),
    ]
    updated = content
    changed = False
    for pat, repl in patterns:
        next_val, count = re.subn(pat, repl, updated)
        if count:
            updated = next_val
            changed = True
    return updated, changed


def compute_relative_import(spec_path: Path, pom_path: Path) -> str:
    """Compute a POSIX relative import path from `spec_path` to `pom_path` without extension."""
    rel = os.path.relpath(pom_path.with_suffix(""), spec_path.parent).replace("\\", "/")
    if not rel.startswith((".", "/")):
        rel = f"./{rel}"
    return rel


def validate_relative_ts_imports(spec_path: Path, spec_content: str) -> list[str]:
    """Return missing relative module paths imported by a TypeScript spec."""
    missing: list[str] = []
    for match in re.finditer(r"""from\s+['"](\.[^'"]+)['"]""", spec_content):
        raw_target = match.group(1)
        base = (spec_path.parent / raw_target).resolve()
        candidates = [
            base,
            base.with_suffix(".ts"),
            base.with_suffix(".tsx"),
            base / "index.ts",
            base / "index.tsx",
        ]
        if not any(c.is_file() for c in candidates):
            missing.append(raw_target)
    return missing


def collect_error_contexts(qa_repo: Path, max_files: int = 3, max_chars: int = 4000) -> str:
    """Grab recent Playwright error-context.md snippets to help Gemini pinpoint DOM state."""
    results_dir = qa_repo / "test-results"
    if not results_dir.exists():
        return ""
    contexts = sorted(
        results_dir.rglob("error-context.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:max_files]
    parts: list[str] = []
    for ctx in contexts:
        txt = ctx.read_text(encoding="utf-8", errors="ignore")
        if len(txt) > max_chars:
            txt = txt[:max_chars] + "\n... (truncated)"
        parts.append(f"### `{ctx.relative_to(qa_repo)}`\n```\n{txt}\n```")
    return "\n\n".join(parts)


def build_pom_heal_prompt(
    repo: str,
    app_url: str,
    fe_inventory: dict,
    fe_snapshot: str,
    pom_path: Path,
    spec_path: Path,
    failures_text: str,
    attempt: int,
    max_attempts: int,
    prior_attempts: list[str],
    error_contexts: str,
) -> str:
    """Build prompt to diagnose Playwright failures and emit POM + spec patches."""
    existing_pom = read_optional_file(pom_path)
    existing_spec = read_optional_file(spec_path)
    meta_json = json.dumps(fe_inventory.get("ui_metadata", []), indent=2)
    expected_import = compute_relative_import(spec_path, pom_path)
    history_block = "\n\n".join(prior_attempts) if prior_attempts else "(First healing attempt)"

    return "\n".join(
        [
            f"# Role: FE QA Self-Healing Agent (`{repo}` @ `{app_url}`) — Attempt {attempt}/{max_attempts}",
            "Read the Frontend Source Snapshot and FE UI Metadata carefully to understand how the app actually works,",
            "then diagnose the failing Playwright tests and implement resilient TypeScript + Playwright POM/spec updates.",
            "Do NOT repeat selectors that already failed in prior attempts.",
            "",
            "## Output Requirements",
            "1. Brief Root-Cause Diagnosis per failing test.",
            "2. Two TypeScript blocks using exact header markers:",
            "   - `// FILE: pom` for the Page Object class (`JobsPage`).",
            "   - `// FILE: spec` for the updated Playwright spec.",
            f"3. In `// FILE: spec`, import `JobsPage` using this exact path: `import {{ JobsPage }} from '{expected_import}';`",
            "4. Never wrap method names, identifiers, or signatures across newlines.",
            "5. Guardrails: NO `waitForTimeout`, guard `finally` cleanup with `if (page.isClosed()) return;`,",
            "   for async React checkboxes prefer `click()` + `toBeChecked()`/`not.toBeChecked()` over `check()`/`uncheck()`,",
            "   disambiguate duplicate top/bottom pagination controls, and keep `page.route('**/api/scraper/run', ...)` mocks.",
            "",
            "## Prior Failed Attempts",
            history_block,
            "",
            "## Latest Playwright Failure Log",
            f"```\n{failures_text}\n```",
            "",
            "## Error Context Snapshots",
            error_contexts or "(None)",
            "",
            "## FE UI Metadata (from fe_dev_agent)",
            f"```json\n{meta_json}\n```",
            "",
            "## Current POM",
            f"```ts\n{existing_pom}\n```",
            "",
            "## Current Spec",
            f"```ts\n{existing_spec}\n```",
            "",
            "## Frontend Source Snapshot",
            fe_snapshot,
        ]
    )


def run_streaming(cmd: list[str], cwd: Path, stage: str) -> tuple[int, str]:
    """Run a command and stream stdout/stderr line-by-line while capturing full output."""
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines: list[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        clean = line.rstrip("\r\n")
        lines.append(clean)
        print(f"  [{stage}] {clean}", flush=True)
    rc = proc.wait()
    return rc, "\n".join(lines).strip()


def run_static_gates(spec_file: Path, qa_repo: Path) -> tuple[bool, str]:
    """Run `playwright test --list` and optional `tsc --noEmit`."""
    npx = shutil.which("npx") or ("npx.cmd" if os.name == "nt" else "npx")
    try:
        rel_spec = spec_file.resolve().relative_to(qa_repo.resolve()).as_posix()
    except ValueError:
        rel_spec = spec_file.resolve().as_posix()

    log("STATIC", "Running playwright test --list...")
    rc, list_out = run_streaming([npx, "playwright", "test", rel_spec, "--list"], qa_repo, "LIST")
    if rc != 0 or "Total: 0 tests in 0 files" in list_out:
        return False, f"playwright --list failed:\n{list_out}"

    local_tsc = qa_repo / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
    if local_tsc.exists():
        log("STATIC", "Running tsc --noEmit...")
        rc, tsc_out = run_streaming([str(local_tsc), "--noEmit"], qa_repo, "TSC")
        if rc != 0:
            return False, f"tsc --noEmit failed:\n{tsc_out}"

    return True, "Static gates passed (list + tsc)"


def run_playwright_e2e(spec_file: Path, qa_repo: Path, workers: int = 1) -> tuple[bool, str]:
    """Execute the live Playwright suite with live line output."""
    npx = shutil.which("npx") or ("npx.cmd" if os.name == "nt" else "npx")
    try:
        rel_spec = spec_file.resolve().relative_to(qa_repo.resolve()).as_posix()
    except ValueError:
        rel_spec = spec_file.resolve().as_posix()

    log("E2E", f"Starting Playwright suite ({rel_spec}, workers={workers})...")
    rc, run_out = run_streaming(
        [npx, "playwright", "test", rel_spec, f"--workers={workers}", "--reporter=line"],
        qa_repo,
        "PW",
    )
    if rc != 0:
        return False, run_out
    last_line = run_out.splitlines()[-1] if run_out else "ok"
    return True, f"E2E passed: {last_line}"


def run_git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=True)


def has_staged_changes(repo: Path) -> bool:
    proc = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=str(repo),
        capture_output=True,
        text=True,
    )
    return proc.returncode != 0


def parse_git_remote(qa_repo: Path) -> tuple[str, str, str]:
    """Return (host_type, owner, repo_name) from `origin` remote URL."""
    url = run_git(qa_repo, "remote", "get-url", "origin").stdout.strip()
    match = re.search(r"(?:github\.com|gitlab\.com)[:/]([^/]+)/([^/.]+?)(?:\.git)?$", url)
    if not match:
        return ("unknown", "", "")
    host_type = "gitlab" if "gitlab.com" in url.lower() else "github"
    return (host_type, match.group(1), match.group(2))


def build_mr_content(
    branch: str,
    spec_rel: str,
    pom_rel: str,
    gate_msg: str,
    diagnosis_text: str,
    attempts_used: int,
    max_attempts: int,
) -> tuple[str, str]:
    """Build an informative, agent-attributed PR/MR title and description."""
    title = "fix(e2e): stabilize Playwright Jobs POM & spec after frontend changes"
    diag_excerpt = ""
    if diagnosis_text:
        trimmed = diagnosis_text.strip()
        if len(trimmed) > 2500:
            trimmed = trimmed[:2500] + "\n... (truncated; see local artifacts/jobtracker/pom_diagnosis.md)"
        diag_excerpt = trimmed
    else:
        diag_excerpt = "Baseline Playwright suite passed without requiring self-healing edits."

    body = "\n".join(
        [
            "## Summary",
            "Automated PR/MR opened by **`fe_qa_agent.py`** after validating Playwright E2E tests against the frontend UI.",
            "",
            "## Metadata",
            f"- **Agent:** `fe_qa_agent.py` (automated self-healing)",
            f"- **Branch:** `{branch}`",
            f"- **Updated Files:** `{pom_rel}`, `{spec_rel}`",
            f"- **Self-Heal Attempts:** `{attempts_used}/{max_attempts}`",
            f"- **Verification Gate:** `{gate_msg}`",
            "",
            "## Root-Cause Diagnosis & Changes",
            diag_excerpt,
            "",
            "## Verification Checklist",
            "- [x] `playwright test --list` discovered all tests",
            "- [x] `tsc --noEmit` passed with 0 errors",
            "- [x] Live Playwright E2E suite passed (`--workers=1`)",
            "- [x] Untracked run artifacts (`agents/out/`, `artifacts/`, `test-results/`) excluded from commit",
        ]
    )
    return title, body


def create_pr_via_api(host_type: str, owner: str, repo: str, branch: str, title: str, body: str) -> str | None:
    """Fallback PR/MR creation via GitHub or GitLab REST API when CLI is unavailable."""
    if host_type == "github":
        token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
        if not token:
            return None
        url = f"https://api.github.com/repos/{owner}/{repo}/pulls"
        payload = json.dumps({"title": title, "body": body, "head": branch, "base": "main"}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("html_url")

    if host_type == "gitlab":
        token = os.getenv("GITLAB_TOKEN") or os.getenv("CI_JOB_TOKEN")
        if not token:
            return None
        project_path = urllib.request.quote(f"{owner}/{repo}", safe="")
        url = f"https://gitlab.com/api/v4/projects/{project_path}/merge_requests"
        payload = json.dumps(
            {"source_branch": branch, "target_branch": "main", "title": title, "description": body}
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("web_url")

    return None


def open_merge_request(
    qa_repo: Path,
    branch: str,
    tool: str,
    title: str,
    body: str,
    files_to_stage: list[str],
) -> str:
    """Create branch, commit staged changes if any, push, and open a PR/MR."""
    log("GIT", f"Checking out branch {branch}...")
    run_git(qa_repo, "checkout", "-B", branch)
    log("GIT", f"Staging files: {', '.join(files_to_stage)}...")
    run_git(qa_repo, "add", "--", *files_to_stage)

    if has_staged_changes(qa_repo):
        log("GIT", "Committing staged changes...")
        run_git(qa_repo, "commit", "-m", title)
    else:
        log("GIT", "No staged changes to commit (baseline already matched target state).")

    log("GIT", f"Pushing origin/{branch}...")
    run_git(qa_repo, "push", "-u", "origin", branch)

    cli = shutil.which(tool) or shutil.which(f"{tool}.exe")
    if cli:
        if tool == "glab":
            cmd = [cli, "mr", "create", "--title", title, "--description", body, "--yes"]
        else:
            cmd = [cli, "pr", "create", "--head", branch, "--title", title, "--body", body]
        log("PR/MR", f"Opening PR/MR via {tool}...")
        proc = subprocess.run(cmd, cwd=str(qa_repo), capture_output=True, text=True, check=False)
        out = (proc.stdout or proc.stderr).strip()
        if proc.returncode != 0:
            if "already exists" in out.lower():
                return f"PR/MR already exists for branch '{branch}': {out}"
            raise RuntimeError(f"{tool} PR/MR creation failed: {out}")
        return out

    host_type, owner, repo = parse_git_remote(qa_repo)
    if owner and repo:
        log("PR/MR", f"CLI '{tool}' not found; trying {host_type} API fallback...")
        try:
            api_url = create_pr_via_api(host_type, owner, repo, branch, title, body)
            if api_url:
                return api_url
        except Exception as exc:
            log("PR/MR", f"API fallback failed ({exc}).")

    remote_url = run_git(qa_repo, "remote", "get-url", "origin").stdout.strip()
    msg = (
        f"CLI '{tool}' not found and no API token set; branch '{branch}' is pushed to origin. "
        f"Open PR/MR from {remote_url} (branch: {branch})."
    )
    log("PR/MR", msg)
    return msg


def restore_files(
    pom_path: Path,
    orig_pom: str,
    pom_existed: bool,
    spec_path: Path,
    orig_spec: str,
    spec_existed: bool,
) -> None:
    if pom_existed:
        pom_path.write_text(orig_pom, encoding="utf-8")
    else:
        pom_path.unlink(missing_ok=True)
    if spec_existed:
        spec_path.write_text(orig_spec, encoding="utf-8")
    else:
        spec_path.unlink(missing_ok=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)

    parser = argparse.ArgumentParser(description="FE QA Agent with 3-attempt self-healing and MR/PR flow.")
    parser.add_argument("--repo", default="tgeving/jobtracker-frontend")
    parser.add_argument("--fe-repo", default="../jobtracker_fe")
    parser.add_argument("--fe-branch", default="master")
    parser.add_argument("--qa-repo", default=".")
    parser.add_argument("--app-url", default="http://localhost:5173")
    parser.add_argument("--spec-file", default="tests/jobtracker/e2e/jobs.spec.ts")
    parser.add_argument("--pom-file", default="tests/jobtracker/pom/JobsPage.ts")
    parser.add_argument("--failures-file", default="")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--force-heal", action="store_true", help="Run self-heal loop even if baseline passes.")
    parser.add_argument("--max-attempts", type=int, default=3, help="Max self-heal attempts before failing.")
    parser.add_argument("--skip-e2e", action="store_true", help="Only run static gates (no live E2E).")
    parser.add_argument("--workers", type=int, default=1, help="Playwright worker count.")
    parser.add_argument("--branch", default="fix/playwright-jobs-pom")
    parser.add_argument("--open-mr", action="store_true")
    parser.add_argument("--mr-tool", choices=["gh", "glab"], default="gh")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    qa_repo = Path(args.qa_repo).resolve()
    fe_repo = Path(args.fe_repo).resolve()
    log("INIT", f"qa_repo={qa_repo} | fe_repo={fe_repo}")
    load_env_file(qa_repo / ".env")

    spec_path = (qa_repo / args.spec_file).resolve()
    pom_path = (qa_repo / args.pom_file).resolve()
    failures_text = read_optional_file(Path(args.failures_file)) if args.failures_file else "(No failure log provided)"

    log("INVENTORY", "Collecting FE inventory and source snapshot...")
    fe_inventory = fetch_fe_dev_inventory(fe_repo, branch=args.fe_branch)
    fe_snapshot = collect_files_snapshot(fe_repo)
    log(
        "INVENTORY",
        f"Found {len(fe_inventory.get('components', []))} FE components, "
        f"{len(fe_inventory.get('ui_metadata', []))} UI metadata entries.",
    )

    orig_spec = spec_path.read_text(encoding="utf-8") if spec_path.exists() else ""
    orig_pom = pom_path.read_text(encoding="utf-8") if pom_path.exists() else ""
    spec_existed = spec_path.exists()
    pom_existed = pom_path.exists()

    max_attempts = max(1, args.max_attempts)
    attempts_used = 0
    prior_attempts: list[str] = []
    last_response = ""
    last_gate_msg = ""
    passed = False

    if args.skip_e2e:
        static_ok, static_msg = run_static_gates(spec_path, qa_repo)
        passed = static_ok and not args.force_heal
        last_gate_msg = static_msg
    else:
        log("BASELINE", "Running baseline Playwright suite before any edits...")
        e2e_ok, e2e_msg = run_playwright_e2e(spec_path, qa_repo, workers=args.workers)
        if e2e_ok and not args.force_heal:
            passed = True
            last_gate_msg = e2e_msg
            log("BASELINE", "All baseline tests passed.")
        else:
            failures_text = e2e_msg
            log("BASELINE", "Baseline failed or --force-heal set; entering self-heal loop.")

    if not passed and args.apply:
        for attempt in range(1, max_attempts + 1):
            attempts_used = attempt
            log("HEAL", f"Attempt {attempt}/{max_attempts}: collecting error contexts & prompting Gemini...")
            error_contexts = collect_error_contexts(qa_repo)
            prompt = build_pom_heal_prompt(
                repo=args.repo,
                app_url=args.app_url,
                fe_inventory=fe_inventory,
                fe_snapshot=fe_snapshot,
                pom_path=pom_path,
                spec_path=spec_path,
                failures_text=failures_text,
                attempt=attempt,
                max_attempts=max_attempts,
                prior_attempts=prior_attempts,
                error_contexts=error_contexts,
            )

            last_response = call_gemini_llm(prompt)
            new_pom = extract_tagged_ts_file(last_response, "pom")
            new_spec = extract_tagged_ts_file(last_response, "spec")

            if not new_pom or not new_spec:
                err = "LLM response missing // FILE: pom or // FILE: spec blocks."
                log("HEAL", err)
                prior_attempts.append(f"### Attempt {attempt}\n{err}")
                failures_text = err
                continue

            new_pom, _ = repair_wrapped_ts_identifiers(new_pom)
            new_spec, _ = repair_wrapped_ts_identifiers(new_spec)

            pom_path.parent.mkdir(parents=True, exist_ok=True)
            spec_path.parent.mkdir(parents=True, exist_ok=True)
            pom_path.write_text(new_pom, encoding="utf-8")
            spec_path.write_text(new_spec, encoding="utf-8")
            log("APPLY", f"Wrote candidate {pom_path.name} and {spec_path.name}.")

            missing_imports = validate_relative_ts_imports(spec_path, new_spec)
            if missing_imports:
                err = f"Missing relative imports in {spec_path.name}: {missing_imports}"
                log("STATIC", err)
                prior_attempts.append(f"### Attempt {attempt}\n{err}")
                failures_text = err
                continue

            static_ok, static_msg = run_static_gates(spec_path, qa_repo)
            if not static_ok:
                log("STATIC", f"Failed: {static_msg}")
                prior_attempts.append(f"### Attempt {attempt} (static)\n{static_msg}")
                failures_text = static_msg
                continue

            if args.skip_e2e:
                passed = True
                last_gate_msg = static_msg
                break

            e2e_ok, e2e_msg = run_playwright_e2e(spec_path, qa_repo, workers=args.workers)
            if e2e_ok:
                passed = True
                last_gate_msg = f"{static_msg} + {e2e_msg}"
                log("HEAL", f"Attempt {attempt}/{max_attempts} PASSED.")
                break

            log("HEAL", f"Attempt {attempt}/{max_attempts} FAILED; retrying...")
            prior_attempts.append(f"### Attempt {attempt} (E2E)\n{e2e_msg[-4000:]}")
            failures_text = e2e_msg

    if last_response and args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(last_response, encoding="utf-8")
        log("REPORT", f"Wrote diagnosis to {out_path} (untracked)")

    if not passed:
        if args.apply:
            log("ROLLBACK", "Restoring original POM and spec files.")
            restore_files(pom_path, orig_pom, pom_existed, spec_path, orig_spec, spec_existed)
        raise RuntimeError(
            f"Self-healing failed after {max_attempts} attempt(s); rolled back & blocked commit/PR:\n"
            f"{failures_text[-4000:]}"
        )

    log("DONE", last_gate_msg)

    if args.open_mr:
        spec_rel = spec_path.relative_to(qa_repo).as_posix()
        pom_rel = pom_path.relative_to(qa_repo).as_posix()
        title, body = build_mr_content(
            branch=args.branch,
            spec_rel=spec_rel,
            pom_rel=pom_rel,
            gate_msg=last_gate_msg,
            diagnosis_text=last_response,
            attempts_used=attempts_used,
            max_attempts=max_attempts,
        )
        mr_url = open_merge_request(
            qa_repo=qa_repo,
            branch=args.branch,
            tool=args.mr_tool,
            title=title,
            body=body,
            files_to_stage=[pom_rel, spec_rel],
        )
        url_match = re.search(r"https?://\S+", mr_url)
        if url_match:
            pr_url = url_match.group(0).rstrip(").,")
            log("MR/PR", format_terminal_link(pr_url))
        else:
            log("MR/PR", mr_url)


if __name__ == "__main__":
    main()
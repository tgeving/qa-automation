import argparse
import json
from pathlib import Path
import re
import subprocess
import urllib.request


def _run_git(repo: Path, args: list[str]) -> str:
    """Run a git command in `repo` and return stdout, or an empty string on failure."""
    if not (repo / ".git").exists():
        return ""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except OSError:
        return ""


def collect_components(fe_repo: Path) -> list[str]:
    """Collect relative paths for frontend component/source files."""
    if not fe_repo.exists():
        return []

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
    exts = {".ts", ".tsx", ".js", ".jsx"}
    components: list[str] = []

    for path in sorted(fe_repo.rglob("*")):
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in exts:
            components.append(path.relative_to(fe_repo).as_posix())

    return components


def collect_test_ids(fe_repo: Path, components: list[str]) -> list[str]:
    """Extract unique `data-testid` attributes from frontend source files."""
    pattern = re.compile(r"""data-testid\s*=\s*["']([^"']+)["']""")
    found: set[str] = set()

    for rel in components:
        file_path = fe_repo / rel
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in pattern.finditer(text):
            tid = match.group(1).strip()
            if tid:
                found.add(tid)

    return sorted(found)


def collect_recent_changes(fe_repo: Path, branch: str = "master", limit: int = 10) -> list[str]:
    """Return recent commit summaries for `branch` (with fallback to HEAD)."""
    log_out = _run_git(fe_repo, ["log", branch, f"-n{limit}", "--oneline"])
    if not log_out:
        log_out = _run_git(fe_repo, ["-n", str(limit), "--oneline"])
    if not log_out:
        return []
    return [line.strip() for line in log_out.splitlines() if line.strip()]


def get_diff(
    repo_slug: str,
    local_path: str | None = None,
    pr_number: str | None = None,
    subdir: str | None = None,
) -> str:
    """Return a frontend diff from a local git repo or GitHub PR diff URL."""
    if local_path:
        changes = collect_recent_changes(Path(local_path), branch="HEAD", limit=15)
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


def build_fe_dev_prompt(pr_id: int | str, fe_diff: str) -> str:
    """Build a structured acceptance-criteria prompt for frontend PR diffs."""
    diff_excerpt = fe_diff.strip() or "(No frontend diff retrieved)"
    return (
        f"Analyze frontend PR #{pr_id} and return JSON with an `acceptance_criteria` list "
        "of objects containing `id`, `layer` ('e2e'), `title`, `given`, `when`, `then`, and "
        "`risk_level`.\n\n"
        f"Diff:\n```diff\n{diff_excerpt}\n```"
    )


def collect_ui_metadata(fe_repo: Path, components: list[str]) -> list[dict]:
    """Extract lightweight accessibility & selector facts for QA diagnosis."""
    metadata: list[dict] = []
    placeholder_re = re.compile(r"""placeholder\s*=\s*["']([^"']+)["']""")
    aria_label_re = re.compile(r"""aria-label\s*=\s*["'{`]([^"'`}]+)["'`}](?:\s*\}?)""")
    button_text_re = re.compile(r"""<button[^>]*>([^<>{}\n]{1,60})</button>""")

    for rel in components:
        if not rel.endswith((".tsx", ".jsx")):
            continue
        file_path = fe_repo / rel
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        placeholders = sorted(set(placeholder_re.findall(text)))
        aria_labels = sorted(set(aria_label_re.findall(text)))
        buttons = sorted({b.strip() for b in button_text_re.findall(text) if b.strip()})
        has_dialog_role = 'role="dialog"' in text or "role='dialog'" in text

        if placeholders or aria_labels or buttons or "Modal" in Path(rel).stem:
            metadata.append(
                {
                    "file": rel,
                    "has_dialog_role": has_dialog_role,
                    "placeholders": placeholders[:20],
                    "aria_labels": aria_labels[:20],
                    "buttons": buttons[:20],
                }
            )
    return metadata


def get_ui_inventory(fe_repo: Path, branch: str = "master") -> dict:
    """Build the UI inventory dictionary expected by `fe_qa_agent.py`."""
    repo_path = Path(fe_repo).resolve()
    components = collect_components(repo_path)
    test_ids = collect_test_ids(repo_path, components)
    recent_changes = collect_recent_changes(repo_path, branch=branch)
    ui_metadata = collect_ui_metadata(repo_path, components)
    return {
        "components": components,
        "test_ids": test_ids,
        "recent_changes": recent_changes,
        "ui_metadata": ui_metadata,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Frontend UI inventory agent.")
    parser.add_argument("--fe-repo", default="../jobtracker-frontend")
    parser.add_argument("--branch", default="master")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    inventory = get_ui_inventory(Path(args.fe_repo), branch=args.branch)
    payload = json.dumps(inventory, indent=2)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")
        print(f"Wrote inventory to {out_path}")
    else:
        print(payload)


if __name__ == "__main__":
    main()
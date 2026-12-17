import argparse
import json
from pathlib import Path
import subprocess
import urllib.request
from project_context import resolve_project, load_project_context


def filter_diff_by_subdir(diff_text: str, subdir: str | None) -> str:
    if not subdir:
        return diff_text
    cleaned = subdir.strip("/")
    if not cleaned:
        return diff_text
    sections = diff_text.split("diff --git ")
    matched = [
        "diff --git " + sec
        for sec in sections[1:]
        if f"a/{cleaned}/" in sec.splitlines()[0] or f"b/{cleaned}/" in sec.splitlines()[0]
    ]
    return "".join(matched)


def get_diff(
    repo_slug: str,
    local_path: str | None,
    pr_number: str | None,
    subdir: str | None = None,
) -> str:
    # Mode 1: Real GitHub PR diff directly via HTTPS (no gh CLI needed)
    if pr_number:
        url = f"https://github.com/{repo_slug}/pull/{pr_number}.diff"
        req = urllib.request.Request(url, headers={"User-Agent": "jobtracker-qa-agent"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            full_diff = resp.read().decode("utf-8")
        scoped = filter_diff_by_subdir(full_diff, subdir)
        return scoped if scoped.strip() else full_diff

    # Mode 2: Local Git repo diff (optionally scoped to subdir)
    if local_path:
        repo_dir = Path(local_path).expanduser().resolve()
        if not repo_dir.exists():
            raise FileNotFoundError(f"Local repo not found at: {repo_dir}")

        path_args = ["--", subdir.strip("/")] if subdir and subdir.strip("/") else []

        working_diff = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", "HEAD", *path_args],
            capture_output=True,
            text=True,
        ).stdout
        if working_diff.strip():
            return working_diff

        commit_diff = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", "HEAD~1", "HEAD", *path_args],
            capture_output=True,
            text=True,
        ).stdout
        if commit_diff.strip():
            return commit_diff

    raise RuntimeError(
        f"No PR number provided and no local git diff found for '{repo_slug}' (subdir={subdir or 'root'})."
    )


def get_openapi_spec(openapi_url: str = "http://localhost:8000/openapi.json") -> dict:
    try:
        with urllib.request.urlopen(openapi_url, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {}


def build_be_dev_prompt(
    pr_number: int,
    diff_text: str,
    openapi_spec: dict,
    repo_slug: str = "tgeving/jobtracker-backend",
    project_context_md: str = "",
) -> str:
    role_instructions = Path("agents/prompts/be_dev_agent.md").read_text(encoding="utf-8")
    schema_text = Path("agents/schemas/acceptance_criteria.schema.json").read_text(encoding="utf-8")
    paths = list(openapi_spec.get("paths", {}).keys())

    parts = [
        role_instructions,
        "\nReturn ONLY valid JSON conforming to this schema:\n",
        schema_text,
        f"\nRepository: {repo_slug}\nPR Number: {pr_number}\n",
        f"OpenAPI Paths Available: {paths}\n",
    ]
    if project_context_md:
        parts.extend(["\nProject Domain Context:\n", project_context_md[:3000], "\n"])
    parts.extend([
        "\nGit Diff (backend):\n```diff\n",
        diff_text[:12000],
        "\n```\n",
    ])
    return "".join(parts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run BE Dev Agent against a local repo or GitHub PR.")
    parser.add_argument("--pr", type=str, default=None, help="GitHub PR number")
    parser.add_argument("--repo", type=str, default="tgeving/jobtracker-backend", help="GitHub owner/repo slug")
    parser.add_argument("--local-path", type=str, default="../jobtracker-backend", help="Path to local jobtracker-backend repo")
    parser.add_argument("--subdir", type=str, default=None, help="Optional subdirectory filter (e.g. 'backend' for monorepos)")
    parser.add_argument(
        "--project",
        default=None,
        help="Target project context key (e.g. jobtracker, holiday_inventory). Auto-detected from --repo if omitted.",
    )
    args = parser.parse_args()

    project_key = resolve_project(project=args.project, repo=getattr(args, "repo", None))
    project_context_md = load_project_context(project_key)

    diff = get_diff(args.repo, args.local_path, args.pr, subdir=args.subdir)
    spec = get_openapi_spec()
    print(
        build_be_dev_prompt(
            int(args.pr or 0),
            diff,
            spec,
            repo_slug=args.repo,
            project_context_md=project_context_md,
        )
    )
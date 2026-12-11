import argparse
import subprocess
from pathlib import Path
import urllib.request


def filter_diff_by_subdir(diff_text: str, subdir: str) -> str:
    sections = diff_text.split("diff --git ")
    matched = [
        "diff --git " + sec
        for sec in sections[1:]
        if f"a/{subdir}/" in sec.splitlines()[0] or f"b/{subdir}/" in sec.splitlines()[0]
    ]
    return "".join(matched)


def get_diff(repo_slug: str, local_path: str | None, pr_number: str | None, subdir: str = "UI") -> str:
    # Mode 1: Real GitHub PR diff directly via HTTPS (no gh CLI needed)
    if pr_number:
        url = f"https://github.com/{repo_slug}/pull/{pr_number}.diff"
        req = urllib.request.Request(url, headers={"User-Agent": "jobtracker-qa-agent"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            full_diff = resp.read().decode("utf-8")
        scoped = filter_diff_by_subdir(full_diff, subdir)
        return scoped if scoped.strip() else full_diff

    # Mode 2: Local Git repo diff scoped to subdir
    if local_path:
        repo_dir = Path(local_path).expanduser().resolve()
        if not repo_dir.exists():
            raise FileNotFoundError(f"Local repo not found at: {repo_dir}")

        working_diff = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", "HEAD", "--", subdir],
            capture_output=True,
            text=True,
        ).stdout
        if working_diff.strip():
            return working_diff

        commit_diff = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", "HEAD~1", "HEAD", "--", subdir],
            capture_output=True,
            text=True,
        ).stdout
        if commit_diff.strip():
            return commit_diff

    raise RuntimeError(f"No PR number provided and no local git diff found for '{subdir}'.")


def build_fe_dev_prompt(pr_number: int, diff_text: str) -> str:
    role_instructions = Path("agents/prompts/fe_dev_agent.md").read_text(encoding="utf-8")
    schema_text = Path("agents/schemas/acceptance_criteria.schema.json").read_text(encoding="utf-8")

    parts = [
        role_instructions,
        "\nReturn ONLY valid JSON conforming to this schema:\n",
        schema_text,
        f"\nRepository: jobtracker-frontend\nPR Number: {pr_number}\n\n",
        "Git Diff (UI/):\n```diff\n",
        diff_text[:12000],
        "\n```\n",
    ]
    return "".join(parts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run FE Dev Agent against a local repo or GitHub PR.")
    parser.add_argument("--pr", type=str, default=None, help="GitHub PR number")
    parser.add_argument("--repo", type=str, default="tgeving/jobTracker", help="GitHub owner/repo slug")
    parser.add_argument("--local-path", type=str, default="../jobTracker", help="Path to local jobTracker repo")
    args = parser.parse_args()

    diff = get_diff(args.repo, args.local_path, args.pr, subdir="UI")
    print(build_fe_dev_prompt(int(args.pr or 0), diff))
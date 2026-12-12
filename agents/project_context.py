from pathlib import Path
from typing import Optional

AGENTS_DIR = Path(__file__).resolve().parent
PROJECTS_DIR = AGENTS_DIR / "projects"

REPO_TO_PROJECT = {
    "tgeving/jobtracker": "jobtracker",
    "tgeving/jobtracker-backend": "jobtracker",
    "tgeving/jobtracker-frontend": "jobtracker",
    "tgeving/holiday_inventory": "holiday_inventory",
    "tgeving/holiday-inventory": "holiday_inventory",
}


def resolve_project(project: Optional[str] = None, repo: Optional[str] = None) -> str:
    """Resolve canonical project key from --project or --repo, defaulting to jobtracker."""
    if project:
        return project.strip().lower().replace("-", "_")
    if repo:
        normalized = repo.strip().lower()
        if normalized in REPO_TO_PROJECT:
            return REPO_TO_PROJECT[normalized]
        repo_name = normalized.split("/")[-1].replace("-", "_")
        if repo_name.startswith("jobtracker"):
            return "jobtracker"
        return repo_name
    return "jobtracker"


def load_project_context(project: str) -> str:
    """Load markdown domain context for the given project if present."""
    context_file = PROJECTS_DIR / f"{project}.md"
    if context_file.exists():
        return context_file.read_text(encoding="utf-8")
    return f"# Project Context: {project}\nNo custom domain context file found at {context_file}."

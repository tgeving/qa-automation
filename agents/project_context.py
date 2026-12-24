from dataclasses import dataclass
from pathlib import Path
from typing import Optional

AGENTS_DIR = Path(__file__).resolve().parent
PROJECTS_DIR = AGENTS_DIR / "projects"

REPO_TO_PROJECT = {
    "tgeving/jobtracker": "jobtracker",
    "tgeving/jobtracker-backend": "jobtracker",
    "tgeving/jobtracker-frontend": "jobtracker",
    "tgeving/holiday_inventory": "holiday_inventory",
    "tgeving/holiday_inventory_be": "holiday_inventory",
    "tgeving/holiday_inventory_fe": "holiday_inventory",
}

PROJECT_ENV_VARS = {
    "jobtracker": ("JOBTRACKER_API_URL", "http://localhost:8000"),
    "holiday_inventory": ("HOLIDAY_INVENTORY_API_URL", "http://localhost:8001"),
}


@dataclass(frozen=True)
class ProjectScope:
    key: str
    api_tests_dir: str
    api_lib_dir: str
    e2e_tests_dir: str
    default_pom_file: str
    default_spec_file: str
    env_var: str
    default_url: str
    artifacts_dir: str
    context_file: Path


def resolve_project(
    project: Optional[str] = None,
    repo: Optional[str] = None,
) -> str:
    if project:
        return project.strip().lower().replace("-", "_")
    if repo:
        normalized_repo = repo.strip().lower()
        for k, v in REPO_TO_PROJECT.items():
            if k.lower() == normalized_repo:
                return v
        # fallback to repo name if not in REPO_TO_PROJECT
        return normalized_repo.split("/")[-1].replace("-", "_")
    return "jobtracker"


def resolve_project_scope(
    project: Optional[str] = None,
    repo: Optional[str] = None,
    local_repo: Optional[str] = None,
) -> ProjectScope:
    key = resolve_project(project=project, repo=repo)
    if not project and not repo and local_repo:
        folder = Path(local_repo).name.lower().replace("-", "_")
        if "holiday_inventory" in folder:
            key = "holiday_inventory"
        elif "jobtracker" in folder:
            key = "jobtracker"

    env_var, default_url = PROJECT_ENV_VARS.get(
        key, (f"{key.upper()}_API_URL", "http://localhost:8000")
    )
    default_pom = (
        "tests/jobtracker/pom/JobsPage.ts"
        if key == "jobtracker"
        else f"tests/{key}/pom/AppPage.ts"
    )
    default_spec = (
        "tests/jobtracker/e2e/jobs.spec.ts"
        if key == "jobtracker"
        else f"tests/{key}/e2e/app.spec.ts"
    )
    return ProjectScope(
        key=key,
        api_tests_dir=f"tests/{key}/api",
        api_lib_dir=f"tests/{key}/api/lib",
        e2e_tests_dir=f"tests/{key}/e2e",
        default_pom_file=default_pom,
        default_spec_file=default_spec,
        env_var=env_var,
        default_url=default_url,
        artifacts_dir=f"artifacts/{key}",
        context_file=PROJECTS_DIR / f"{key}.md",
    )


def load_project_context(
    project: Optional[str] = None,
    repo: Optional[str] = None,
    local_repo: Optional[str] = None,
) -> str:
    scope = resolve_project_scope(project=project, repo=repo, local_repo=local_repo)
    if scope.context_file.exists():
        return scope.context_file.read_text(encoding="utf-8")
    return ""
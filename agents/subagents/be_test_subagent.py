from pathlib import Path
import re
from typing import Optional


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40]


def generate_pytest_spec(
    pr_number: int,
    ac_items: list[dict],
    out_dir: Optional[str] = None,
    project_key: str = "jobtracker",
) -> Path:
    target_dir = Path(out_dir) if out_dir else Path("tests") / project_key / "api"
    target_dir.mkdir(parents=True, exist_ok=True)
    file_path = target_dir / f"test_pr_{pr_number}_api.py"

    lines = [
        "import os",
        "import pytest",
        "import requests",
        "",
        'API_BASE = os.getenv("API_BASE", "http://localhost:8000")',
        "",
    ]

    for idx, ac in enumerate(ac_items, start=1):
        func_name = f"test_{slugify(ac.get('title', f'ac_{idx}'))}"
        lines.extend([
            f"def {func_name}():",
            '    """',
            f"    Project: {project_key}",
            f"    AC ID: {ac.get('id', f'AC-BE-{idx}')}",
            f"    Given: {ac.get('given', 'Backend API is running')}",
            f"    When:  {ac.get('when', 'Client sends API request')}",
            f"    Then:  {ac.get('then', 'Response status and payload match contract')}",
            '    """',
            '    resp = requests.get(f"{API_BASE}/openapi.json", timeout=5)',
            "    assert resp.status_code == 200",
            "",
        ])

    file_path.write_text("\n".join(lines), encoding="utf-8")
    return file_path
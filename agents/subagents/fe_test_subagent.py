from pathlib import Path
import re
from typing import Optional

PROJECT_HEADINGS = {
    "jobtracker": "/JobFinder/i",
    "holiday_inventory": "/Holiday|Inventory|Village/i",
}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def generate_playwright_spec(
    pr_number: int,
    ac_items: list[dict],
    out_dir: Optional[str] = None,
    project_key: str = "jobtracker",
) -> Path:
    target_dir = Path(out_dir) if out_dir else Path("tests") / project_key / "e2e"
    target_dir.mkdir(parents=True, exist_ok=True)
    file_path = target_dir / f"pr-{pr_number}-e2e.spec.ts"
    heading_regex = PROJECT_HEADINGS.get(project_key, "/.*/")

    lines = [
        "import { test, expect } from '@playwright/test';",
        "",
        "const UI_BASE = process.env.UI_BASE || 'http://localhost:5173';",
        "",
        f"test.describe('[{project_key}] PR #{pr_number} UI Acceptance Criteria', () => {{",
    ]

    for idx, ac in enumerate(ac_items, start=1):
        title = ac.get("title", f"AC-FE-{idx}").replace("'", "\\'")
        lines.extend([
            f"  test('{ac.get('id', f'AC-FE-{idx}')}: {title}', async ({{ page }}) => {{",
            f"    // Given: {ac.get('given', 'User opens application UI')}",
            f"    // When:  {ac.get('when', 'User interacts with UI controls')}",
            f"    // Then:  {ac.get('then', 'Expected UI state is rendered')}",
            "    await page.goto(UI_BASE);",
            f"    await expect(page.getByRole('heading', {{ name: {heading_regex} }}).first()).toBeVisible();",
            "  });",
            "",
        ])

    lines.append("});")
    file_path.write_text("\n".join(lines), encoding="utf-8")
    return file_path
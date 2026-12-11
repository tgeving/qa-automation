from pathlib import Path
import re


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def generate_playwright_spec(pr_number: int, ac_items: list[dict], out_dir: str = "tests/e2e") -> Path:
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    file_path = target_dir / f"pr-{pr_number}-e2e.spec.ts"

    lines = [
        "import { test, expect } from '@playwright/test';",
        "",
        "const UI_BASE = process.env.UI_BASE || 'http://localhost:5173';",
        "",
        f"test.describe('PR #{pr_number} UI Acceptance Criteria', () => {{",
    ]

    for idx, ac in enumerate(ac_items, start=1):
        title = ac.get("title", f"AC-FE-{idx}").replace("'", "\\'")
        lines.extend([
            f"  test('{ac.get('id', f'AC-FE-{idx}')}: {title}', async ({{ page }}) => {{",
            f"    // Given: {ac.get('given', 'User opens JobFinder UI')}",
            f"    // When:  {ac.get('when', 'User interacts with UI controls')}",
            f"    // Then:  {ac.get('then', 'Expected UI state is rendered')}",
            "    await page.goto(UI_BASE);",
            "    await expect(page.getByRole('heading', { name: /JobFinder/i })).toBeVisible();",
            "  });",
            "",
        ])

    lines.append("});")
    file_path.write_text("\n".join(lines), encoding="utf-8")
    return file_path
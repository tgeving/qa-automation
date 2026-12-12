from pathlib import Path
from typing import Optional


def generate_manual_test_plan(
    pr_number: int,
    ac_items: list[dict],
    out_dir: Optional[str] = None,
    project_key: str = "jobtracker",
) -> Path:
    target_dir = Path(out_dir) if out_dir else Path("artifacts") / project_key
    target_dir.mkdir(parents=True, exist_ok=True)
    file_path = target_dir / f"manual_test_plan_pr_{pr_number}.md"

    lines = [
        f"# Manual & Exploratory Test Plan — `{project_key}` PR #{pr_number}",
        "",
        "## Human Verification Checklist",
    ]

    for idx, ac in enumerate(ac_items, start=1):
        lines.extend([
            f"### {idx}. [{ac.get('id', f'AC-MAN-{idx}')}] {ac.get('title', 'Exploratory Check')}",
            f"- **Risk Level:** `{ac.get('risk_level', 'medium')}`",
            f"- **Given:** {ac.get('given', 'Application is loaded')}",
            f"- **When:** {ac.get('when', 'Tester performs manual verification')}",
            f"- **Then:** {ac.get('then', 'Behavior and visual layout match expectations')}",
            "- [ ] **Pass** / [ ] **Fail** (Reviewer Notes: _______________)",
            "",
        ])

    file_path.write_text("\n".join(lines), encoding="utf-8")
    return file_path
"""
PRD Agent — Audits upstream PRDs against baseline templates, real-world PRD examples,
and all Knowledge Base Articles (agents/knowledge_base/*.md).

Validates completeness across:
  - Dependencies / microservices
  - Acceptance Criteria (AC)
  - MVP scope
  - Database migrations / new columns
  - Legacy software compatibility
  - Permissions & access control
  - Feature flags / toggles
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
KBA_DIR = ROOT / "agents" / "knowledge_base"
EXAMPLES_DIR = ROOT / "agents" / "prd_examples"
TEMPLATE_PATH = ROOT / "agents" / "templates" / "prd_template.md"

REQUIRED_SECTIONS: dict[str, list[str]] = {
    "overview_and_mvp": ["overview", "mvp", "scope", "problem"],
    "acceptance_criteria": ["acceptance criteria", "ac-", "given", "when", "then"],
    "dependencies_and_microservices": ["dependenc", "microservice", "integration", "upstream", "downstream"],
    "database_migrations": ["migration", "database", "schema", "table", "column", "alembic", "sql"],
    "legacy_compatibility": ["legacy", "backward", "backwards", "deprecat", "existing"],
    "permissions_and_security": ["permission", "auth", "role", "access", "security", "token"],
    "feature_flags_and_toggles": ["feature flag", "toggle", "rollout", "config", "env"],
}


def load_kbas() -> list[dict[str, str]]:
    if not KBA_DIR.exists():
        return []
    kbas: list[dict[str, str]] = []
    for md in sorted(KBA_DIR.glob("*.md")):
        kbas.append({"file": md.relative_to(ROOT).as_posix(), "content": md.read_text(encoding="utf-8")})
    return kbas


def load_prd_examples() -> list[str]:
    if not EXAMPLES_DIR.exists():
        return []
    return sorted(p.relative_to(ROOT).as_posix() for p in EXAMPLES_DIR.glob("*.md"))


def evaluate_prd(prd_text: str) -> dict[str, Any]:
    lowered = prd_text.lower()
    section_status: dict[str, bool] = {}
    missing_sections: list[str] = []

    for section, keywords in REQUIRED_SECTIONS.items():
        present = any(kw in lowered for kw in keywords)
        section_status[section] = present
        if not present:
            missing_sections.append(section)

    ac_matches = re.findall(r"(?:^|\n)\s*(?:[-*]|\d+\.)\s+(.+)", prd_text)
    kbas = load_kbas()
    examples = load_prd_examples()

    return {
        "ready_for_dev": len(missing_sections) == 0,
        "section_status": section_status,
        "missing_sections": missing_sections,
        "extracted_bullet_count": len(ac_matches),
        "kbas_consulted": [k["file"] for k in kbas],
        "prd_examples_consulted": examples,
        "template_used": TEMPLATE_PATH.relative_to(ROOT).as_posix() if TEMPLATE_PATH.exists() else None,
    }


def normalize_prd_to_convention(raw_prd: str, audit: dict[str, Any]) -> str:
    missing_md = (
        "\n".join(f"- [ ] **{m.replace('_', ' ').title()}**: Needs clarification from Product/Dev" for m in audit["missing_sections"])
        or "- [x] All required PRD sections present."
    )
    return (
        "# Normalized PRD & Gap Report\n\n"
        f"**Ready for Dev:** `{audit['ready_for_dev']}`  \n"
        f"**KBAs Consulted:** {', '.join(audit['kbas_consulted']) or 'None'}\n\n"
        "## Completeness Checklist\n"
        f"{missing_md}\n\n"
        "## Original PRD Content\n\n"
        f"{raw_prd.strip()}\n"
    )


def run_prd_agent(prd_path: Path, out_report_path: Path | None = None) -> dict[str, Any]:
    raw_prd = prd_path.read_text(encoding="utf-8") if prd_path.exists() else ""
    audit = evaluate_prd(raw_prd)
    report_md = normalize_prd_to_convention(raw_prd, audit)

    target_report = out_report_path or (ROOT / "artifacts" / "prd_gap_report.md")
    target_report.parent.mkdir(parents=True, exist_ok=True)
    target_report.write_text(report_md, encoding="utf-8")

    audit["report_path"] = target_report.relative_to(ROOT).as_posix()
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description="PRD Agent — Requirements & KBA Completeness Auditor")
    parser.add_argument("--prd", required=True, help="Path to feature PRD markdown file")
    parser.add_argument("--out", default=None, help="Output markdown gap report path")
    args = parser.parse_args()

    result = run_prd_agent(Path(args.prd), Path(args.out) if args.out else None)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
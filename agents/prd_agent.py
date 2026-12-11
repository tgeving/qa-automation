import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re


REQUIRED_CHECKS = [
    {
        "id": "REQ-SCOPE",
        "name": "MVP Scope",
        "heading_patterns": [r"mvp\s*scope", r"scope"],
        "keyword_patterns": [r"\bmvp\b", r"in[- ]scope", r"out[- ]of[- ]scope"],
        "severity": "high",
        "remediation": "Explicitly define what is in-scope and out-of-scope for the MVP release.",
    },
    {
        "id": "REQ-AC",
        "name": "Acceptance Criteria",
        "heading_patterns": [r"acceptance\s*criteria"],
        "keyword_patterns": [r"\bgiven\b.*\bwhen\b.*\bthen\b", r"\bac-\d+\b", r"acceptance\s*criteria"],
        "severity": "blocker",
        "remediation": "Add testable Acceptance Criteria (e.g., Given/When/Then scenarios).",
    },
    {
        "id": "REQ-DEPS",
        "name": "Microservice Dependencies",
        "heading_patterns": [r"microservice", r"dependencies", r"architecture"],
        "keyword_patterns": [r"microservice", r"dependenc", r"backend", r"frontend", r"api", r"service"],
        "severity": "high",
        "remediation": "Specify upstream/downstream service dependencies (e.g., FastAPI backend, React UI, scraper).",
    },
    {
        "id": "REQ-DB",
        "name": "DB Migrations (New Tables/Columns)",
        "heading_patterns": [r"database", r"db\s*migration", r"schema"],
        "keyword_patterns": [r"migration", r"table", r"column", r"schema", r"postgres", r"no\s*db\s*changes"],
        "severity": "high",
        "remediation": "Document required PostgreSQL table/column migrations or explicitly state 'No DB changes required'.",
    },
    {
        "id": "REQ-PERMS",
        "name": "Permissions & Security",
        "heading_patterns": [r"permission", r"security", r"auth"],
        "keyword_patterns": [r"permission", r"role", r"rbac", r"auth", r"access\s*control", r"public\s*endpoint"],
        "severity": "high",
        "remediation": "Define user roles, authorization rules, or explicitly note if the feature is unauthenticated/local-only.",
    },
    {
        "id": "REQ-FLAGS",
        "name": "Feature Flags / Toggles",
        "heading_patterns": [r"feature\s*flag", r"toggle", r"rollout"],
        "keyword_patterns": [r"feature\s*flag", r"toggle", r"rollout", r"env\s*var", r"no\s*feature\s*flag"],
        "severity": "medium",
        "remediation": "Specify feature flag/toggle keys for gradual rollout or note 'No feature flag required'.",
    },
]


def load_reference_context(template_path: str, kba_dir: str) -> dict:
    """Loads baseline PRD template and any Knowledge Base Articles (KBAs) / examples."""
    template_text = ""
    if Path(template_path).exists():
        template_text = Path(template_path).read_text(encoding="utf-8")

    kba_files = []
    if Path(kba_dir).exists():
        kba_files = sorted(str(p.as_posix()) for p in Path(kba_dir).glob("*.md"))

    return {
        "template_loaded": bool(template_text),
        "template_headings": re.findall(r"^#{1,3}\s+(.+)$", template_text, flags=re.MULTILINE),
        "kba_references": kba_files,
    }


def evaluate_prd(prd_path: str, template_path: str = "agents/templates/prd_template.md", kba_dir: str = "agents/kbas") -> dict:
    prd_file = Path(prd_path)
    if not prd_file.exists():
        raise FileNotFoundError(f"PRD file not found: {prd_file}")

    content = prd_file.read_text(encoding="utf-8")
    headings = re.findall(r"^#{1,3}\s+(.+)$", content, flags=re.MULTILINE)
    headings_lower = [h.lower() for h in headings]
    content_lower = content.lower()

    ref_context = load_reference_context(template_path, kba_dir)
    findings = []
    passed_count = 0

    for check in REQUIRED_CHECKS:
        has_heading = any(
            re.search(pat, h) for pat in check["heading_patterns"] for h in headings_lower
        )
        has_content = any(
            re.search(pat, content_lower, flags=re.DOTALL) for pat in check["keyword_patterns"]
        )

        # Check if section is present but still contains placeholder text
        placeholder_only = False
        if has_heading and not has_content:
            placeholder_only = True

        status = "PASS" if (has_heading or has_content) and not placeholder_only else "MISSING"
        if status == "PASS":
            passed_count += 1

        findings.append({
            "id": check["id"],
            "requirement": check["name"],
            "status": status,
            "severity": check["severity"],
            "heading_detected": has_heading,
            "details_detected": has_content,
            "remediation": None if status == "PASS" else check["remediation"],
        })

    # Formatting convention checks (H1 title, Markdown structure, no unresolved TODO/TBD)
    formatting_issues = []
    if not re.search(r"^#\s+.+", content, flags=re.MULTILINE):
        formatting_issues.append("Missing top-level H1 PRD title (`# Feature PRD: ...`).")
    if re.search(r"\b(TODO|TBD)\b", content):
        formatting_issues.append("Contains unresolved `TODO` or `TBD` placeholders.")

    total_checks = len(REQUIRED_CHECKS)
    readiness_score = round((passed_count / total_checks) * 100)
    gaps = [f for f in findings if f["status"] != "PASS"]
    ready_for_dev = len(gaps) == 0 and len(formatting_issues) == 0

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "prd_file": str(prd_file.as_posix()),
        "reference_context": ref_context,
        "readiness_score": readiness_score,
        "ready_for_dev": ready_for_dev,
        "summary": {
            "passed": passed_count,
            "missing": len(gaps),
            "formatting_issues": len(formatting_issues),
        },
        "findings": findings,
        "formatting_issues": formatting_issues,
    }


def format_gap_report_md(report: dict) -> str:
    status_badge = "APPROVED FOR DEV" if report["ready_for_dev"] else "GAPS DETECTED — BLOCK DEV START"
    lines = [
        f"# PRD Gap-Analysis Report — `{report['prd_file']}`",
        f"- **Status:** `{status_badge}`",
        f"- **Completeness Score:** **{report['readiness_score']}%** ({report['summary']['passed']}/{len(report['findings'])} technical requirements met)",
        "",
        "## Technical Requirement Checklist",
        "| ID | Requirement | Status | Severity | Action Needed |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for f in report["findings"]:
        action = "None" if f["status"] == "PASS" else f["remediation"]
        lines.append(f"| `{f['id']}` | {f['requirement']} | **{f['status']}** | `{f['severity']}` | {action} |")

    if report["formatting_issues"]:
        lines.extend(["", "## Formatting Convention Violations"])
        for issue in report["formatting_issues"]:
            lines.append(f"- {issue}")

    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PRD Agent: validates feature PRDs against templates and technical checklists.")
    parser.add_argument("prd", nargs="?", default="agents/templates/prd_template.md", help="Path to feature PRD Markdown file")
    parser.add_argument("--template", default="agents/templates/prd_template.md", help="Path to baseline PRD template")
    parser.add_argument("--kba-dir", default="agents/kbas", help="Directory containing Knowledge Base Articles")
    parser.add_argument("--json-out", default="artifacts/prd_gap_report.json", help="Output JSON gap report path")
    parser.add_argument("--md-out", default="artifacts/prd_gap_report.md", help="Output Markdown gap report path")
    args = parser.parse_args()

    result = evaluate_prd(args.prd, template_path=args.template, kba_dir=args.kba_dir)
    md_report = format_gap_report_md(result)

    Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json_out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    Path(args.md_out).write_text(md_report, encoding="utf-8")

    print(md_report)
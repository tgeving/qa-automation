import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import urllib.request

from be_dev_agent import build_dev_qa_prompt as build_be_dev_prompt, get_diff as get_be_diff, get_openapi_spec
from fe_dev_agent import build_fe_dev_prompt, get_diff as get_fe_diff
from llm_client import generate_code_with_gemini


def fetch_pr_metadata(repo_slug: str, pr_number: int) -> dict | None:
    """Fetches metadata for a specific PR number via GitHub's REST API."""
    url = f"https://api.github.com/repos/{repo_slug}/pulls/{pr_number}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "jobtracker-master-dev-agent",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            pr = json.loads(resp.read().decode("utf-8"))
        ticket_match = re.search(r"\b([A-Z]+-\d+)\b", f"{pr.get('title', '')} {pr.get('head', {}).get('ref', '')}")
        return {
            "number": pr["number"],
            "title": pr["title"],
            "branch": pr["head"]["ref"],
            "merged_at": pr.get("merged_at"),
            "html_url": pr["html_url"],
            "ticket_key": ticket_match.group(1) if ticket_match else "UNLINKED",
        }
    except Exception:
        return None


def fetch_latest_merged_pr(repo_slug: str, base_branch: str = "main") -> dict | None:
    """Detects the most recently merged PR into main via GitHub's REST API."""
    url = f"https://api.github.com/repos/{repo_slug}/pulls?state=closed&base={base_branch}&sort=updated&direction=desc&per_page=10"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "jobtracker-master-dev-agent",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        pulls = json.loads(resp.read().decode("utf-8"))

    for pr in pulls:
        if pr.get("merged_at"):
            ticket_match = re.search(r"\b([A-Z]+-\d+)\b", f"{pr['title']} {pr['head']['ref']}")
            return {
                "number": pr["number"],
                "title": pr["title"],
                "branch": pr["head"]["ref"],
                "merged_at": pr["merged_at"],
                "html_url": pr["html_url"],
                "ticket_key": ticket_match.group(1) if ticket_match else "UNLINKED",
            }
    return None


def detect_changed_domains(
    repo_slug: str,
    local_path: str | None,
    pr_number: int | None,
    domain_hint: str | None = None,
) -> dict[str, bool]:
    """Determines whether backend and/or frontend changes are present."""
    if domain_hint == "backend":
        return {"backend": True, "frontend": False}
    if domain_hint == "frontend":
        return {"backend": False, "frontend": True}

    if pr_number:
        url = f"https://github.com/{repo_slug}/pull/{pr_number}.diff"
        req = urllib.request.Request(url, headers={"User-Agent": "jobtracker-master-dev-agent"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            diff_text = resp.read().decode("utf-8")
    elif local_path:
        repo_dir = Path(local_path).expanduser().resolve()
        diff_text = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", "HEAD~1", "HEAD", "--name-only"],
            capture_output=True,
            text=True,
        ).stdout
    else:
        return {"backend": False, "frontend": False}

    has_be_markers = ("backend/" in diff_text) or bool(re.search(r"\.py\b", diff_text))
    has_fe_markers = ("UI/" in diff_text) or ("frontend/" in diff_text) or bool(
        re.search(r"\.(tsx?|jsx?|css|html)\b", diff_text)
    )

    if "backend" in repo_slug.lower() and not has_fe_markers:
        return {"backend": True, "frontend": False}
    if "frontend" in repo_slug.lower() and not has_be_markers:
        return {"backend": False, "frontend": True}

    return {"backend": has_be_markers, "frontend": has_fe_markers}


def _extract_json_payload(raw_text: str) -> dict | list | None:
    """Extracts JSON from model output even if wrapped in markdown code fences or prose."""
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", raw_text.strip(), flags=re.IGNORECASE | re.MULTILINE)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    obj_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if obj_match:
        try:
            return json.loads(obj_match.group(0))
        except json.JSONDecodeError:
            pass

    arr_match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
    if arr_match:
        try:
            return json.loads(arr_match.group(0))
        except json.JSONDecodeError:
            pass

    return None


def _parse_acceptance_criteria(prompt_text: str, fallback_id_prefix: str, fallback_title: str) -> list[dict]:
    """Calls Gemini to generate structured JSON Acceptance Criteria from a dev agent prompt."""
    default_layer = "e2e" if fallback_id_prefix == "FE" else "api"
    raw = generate_code_with_gemini(
        system_instruction=(
            "You are a senior QA & Dev agent. Return ONLY valid JSON matching the requested "
            "acceptance_criteria schema, with no markdown fences or extra commentary."
        ),
        user_prompt=prompt_text,
    )
    if raw:
        parsed = _extract_json_payload(raw)
        acs = parsed.get("acceptance_criteria") if isinstance(parsed, dict) else parsed
        if isinstance(acs, list) and len(acs) > 0:
            normalized: list[dict] = []
            for idx, item in enumerate(acs, start=1):
                if isinstance(item, dict):
                    ac_item = dict(item)
                    ac_item.setdefault("id", f"{fallback_id_prefix}-{idx}")
                    ac_item.setdefault("layer", default_layer)
                    ac_item.setdefault("risk_level", "medium")
                    normalized.append(ac_item)
            if normalized:
                return normalized

    return [
        {
            "id": f"{fallback_id_prefix}-1",
            "layer": default_layer,
            "title": fallback_title,
            "given": "The application is running and job records are displayed",
            "when": "A user views the jobs table after the recent change",
            "then": "The updated UI or API behavior is rendered accurately",
            "risk_level": "medium",
        }
    ]


def format_ready_for_testing_summary(handoff: dict) -> str:
    """Formats the Markdown 'Ready for Testing' ticket comment with human-review sign-off notes."""
    meta = handoff.get("pr_metadata") or {}
    pr_url = meta.get("html_url", "Local Commit (No Remote PR)")
    pr_title = meta.get("title", "Local Repository Change")
    ticket_key = meta.get("ticket_key", "UNLINKED")
    domains = [k for k, v in handoff["domains_impacted"].items() if v]

    lines = [
        f"## Ready for Testing — {ticket_key}",
        f"- **Source Repository:** `{handoff['source_repo']}`",
        f"- **Merged PR:** [{pr_title} (#{handoff['pr_number']})]({pr_url})",
        f"- **Impacted Domains:** {', '.join(domains) if domains else 'none'}",
        f"- **Status:** Flagged as `READY FOR TESTING`",
        "",
        "### Dev Agent Acceptance Criteria Handoff",
        "- Structured AC prompts generated for: " + (", ".join(handoff["agent_prompts"].keys()) or "None"),
        f"- Acceptance criteria items generated: {len(handoff.get('acceptance_criteria', []))}",
        "- Full JSON handoff payload saved to `artifacts/dev_handoff.json` for `QA Agent` triage.",
        "",
        "### Human-Review Sign-Off Notes",
        "- [ ] **Dev Lead / Author Sign-Off:** Confirmed merged diff and generated Acceptance Criteria accurately reflect intended behavior.",
        "- [ ] **QA Human Review Gate:** Automated tests generated by `QA Agent` must be reviewed via Pull Request before merging to `main`.",
    ]
    return "\n".join(lines)


def run_master_dev_agent(
    repo_slug: str,
    local_path: str | None,
    pr_number: int | None,
    out_json: str,
    out_md: str,
    be_repo_slug: str = "tgeving/jobtracker-backend",
    be_local_path: str | None = "../jobtracker-backend",
    fe_repo_slug: str = "tgeving/jobtracker-frontend",
    fe_local_path: str | None = "../jobtracker-frontend",
) -> dict:
    pr_meta = None
    if pr_number is None and local_path is None:
        pr_meta = fetch_latest_merged_pr(repo_slug)
        if pr_meta:
            pr_number = pr_meta["number"]
    elif pr_number:
        pr_meta = fetch_pr_metadata(repo_slug, pr_number)

    domains = detect_changed_domains(repo_slug, local_path, pr_number)
    pr_id = pr_number or 0
    pr_arg = str(pr_number) if pr_number else None

    handoff_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_repo": repo_slug,
        "pr_number": pr_id,
        "pr_metadata": pr_meta,
        "ticket_status": "READY_FOR_TESTING",
        "domains_impacted": domains,
        "agent_prompts": {},
        "acceptance_criteria": [],
    }

    generated_acs: list[dict] = []

    if domains["backend"]:
        target_be_repo = be_repo_slug if pr_arg else repo_slug
        target_be_local = be_local_path if not pr_arg else None
        be_diff = get_be_diff(target_be_repo, target_be_local, pr_arg, subdir=None)
        spec = get_openapi_spec()
        be_prompt = build_be_dev_prompt(pr_id, be_diff, spec)
        handoff_payload["agent_prompts"]["be_dev_agent"] = be_prompt
        generated_acs.extend(
            _parse_acceptance_criteria(be_prompt, "BE", f"Verify backend changes in PR #{pr_id}")
        )

    if domains["frontend"]:
        target_fe_repo = fe_repo_slug if pr_arg else repo_slug
        target_fe_local = fe_local_path if not pr_arg else None
        fe_diff = get_fe_diff(target_fe_repo, target_fe_local, pr_arg, subdir=None)
        fe_prompt = build_fe_dev_prompt(pr_id, fe_diff)
        handoff_payload["agent_prompts"]["fe_dev_agent"] = fe_prompt
        generated_acs.extend(
            _parse_acceptance_criteria(fe_prompt, "FE", f"Verify frontend changes in PR #{pr_id}")
        )

    handoff_payload["acceptance_criteria"] = generated_acs

    summary_md = format_ready_for_testing_summary(handoff_payload)
    handoff_payload["ready_for_testing_summary"] = summary_md

    json_path = Path(out_json)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(handoff_payload, indent=2), encoding="utf-8")

    md_path = Path(out_md)
    md_path.write_text(summary_md, encoding="utf-8")
    return handoff_payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Master Dev Agent: tracks merged PRs and formats Ready for Testing summaries.")
    parser.add_argument("--repo", type=str, default="tgeving/jobtracker-backend", help="Primary GitHub repo slug")
    parser.add_argument("--local-path", type=str, default="../jobtracker-backend", help="Primary local repo path")
    parser.add_argument("--be-repo", type=str, default="tgeving/jobtracker-backend", help="Backend GitHub repo slug")
    parser.add_argument("--be-local-path", type=str, default="../jobtracker-backend", help="Local path to jobtracker-backend")
    parser.add_argument("--fe-repo", type=str, default="tgeving/jobtracker-frontend", help="Frontend GitHub repo slug")
    parser.add_argument("--fe-local-path", type=str, default="../jobtracker-frontend", help="Local path to jobtracker-frontend")
    parser.add_argument("--pr", type=int, default=None, help="Specific PR number")
    parser.add_argument("--latest-merged", action="store_true", help="Detect latest PR merged into main via GitHub API")
    parser.add_argument("--out", type=str, default="artifacts/dev_handoff.json", help="Output JSON handoff path")
    parser.add_argument("--summary-out", type=str, default="artifacts/ready_for_testing.md", help="Output Markdown summary path")
    args = parser.parse_args()

    local_target = None if (args.pr or args.latest_merged) else args.local_path
    result = run_master_dev_agent(
        repo_slug=args.repo,
        local_path=local_target,
        pr_number=args.pr,
        out_json=args.out,
        out_md=args.summary_out,
        be_repo_slug=args.be_repo,
        be_local_path=args.be_local_path,
        fe_repo_slug=args.fe_repo,
        fe_local_path=args.fe_local_path,
    )
    print(result["ready_for_testing_summary"])
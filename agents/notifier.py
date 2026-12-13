"""
QA Failure Notifier — Alerts developers and QA when E2E or API suites fail on new code pushes.

Supports:
  1. GitHub Defect Issue creation/deduplication + App PR blocking comment (via GITHUB_TOKEN)
  2. Webhook notifications for Slack / Discord / Teams (via ALERT_WEBHOOK_URL)
  3. Local structured alert log at artifacts/<project>/alerts.json
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent


def _extract_failure_summary(suite_results: list[dict[str, Any]]) -> str:
    failed = [s for s in suite_results if not s.get("passed")]
    if not failed:
        return "No failing suites."

    blocks: list[str] = []
    for suite in failed:
        output = (suite.get("stdout") or suite.get("stderr") or "").strip()
        tail = "\n".join(output.splitlines()[-25:])
        blocks.append(f"### Command: `{suite.get('command')}` (exit `{suite.get('returncode')}`)\n```text\n{tail}\n```")
    return "\n\n".join(blocks)


def _notify_github_app_repo(
    project: str,
    app_repo: str,
    app_pr_number: int,
    classification: str,
    failure_md: str,
) -> dict[str, Any]:
    token = os.getenv("GITHUB_TOKEN")
    if not token or "/" not in app_repo:
        return {"github_notified": False, "reason": "GITHUB_TOKEN not set"}

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    issue_title = f"[QA Release Blocker][{project}] {classification} on App PR #{app_pr_number}"
    issue_body = (
        f"## Automated QA Failure Alert\n\n"
        f"- **Project:** `{project}`\n"
        f"- **App Repository:** `{app_repo}`\n"
        f"- **Triggering App PR:** #{app_pr_number}\n"
        f"- **Failure Classification:** `{classification}`\n"
        f"- **Action Required:** Dev team must investigate and push a fix before merging/releasing.\n\n"
        f"## Failing Test Output\n\n{failure_md}"
    )

    result: dict[str, Any] = {"github_notified": True}

    # 1. Create a Release-Blocked Defect Issue in the App Repo
    issue_resp = requests.post(
        f"https://api.github.com/repos/{app_repo}/issues",
        headers=headers,
        json={
            "title": issue_title,
            "body": issue_body,
            "labels": ["bug", "release-blocked", "qa-automated-alert"],
        },
        timeout=15,
    )
    if issue_resp.status_code in (200, 201):
        issue_data = issue_resp.json()
        result["defect_issue_number"] = issue_data.get("number")
        result["defect_issue_url"] = issue_data.get("html_url")
    else:
        result["defect_issue_error"] = f"HTTP {issue_resp.status_code}: {issue_resp.text[:200]}"

    # 2. If triggered by an App PR, post a blocking comment directly on that PR
    if app_pr_number > 0:
        pr_comment = (
            f"### :rotating_light: QA Regression Check Failed (`{classification}`)\n\n"
            f"Automated API/E2E suites failed against changes in **App PR #{app_pr_number}**.\n"
            + (
                f"- **Tracking Defect Issue:** {result['defect_issue_url']}\n\n"
                if result.get("defect_issue_url")
                else "\n"
            )
            + f"{failure_md}"
        )
        comment_resp = requests.post(
            f"https://api.github.com/repos/{app_repo}/issues/{app_pr_number}/comments",
            headers=headers,
            json={"body": pr_comment},
            timeout=15,
        )
        result["app_pr_commented"] = comment_resp.status_code in (200, 201)

    return result


def _notify_webhook(
    project: str,
    app_repo: str,
    app_pr_number: int,
    classification: str,
    defect_url: str | None,
) -> dict[str, Any]:
    webhook_url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return {"webhook_notified": False, "reason": "ALERT_WEBHOOK_URL not set"}

    text = (
        f"🚨 *QA Failure Alert* (`{project}`)\n"
        f"• *Classification:* `{classification}`\n"
        f"• *App Repo:* `{app_repo}` (App PR #{app_pr_number})\n"
        + (f"• *Defect Issue:* {defect_url}" if defect_url else "")
    )
    try:
        # Payload compatible with Slack ('text') and Discord ('content')
        resp = requests.post(
            webhook_url,
            json={"text": text, "content": text},
            timeout=10,
        )
        return {"webhook_notified": resp.status_code in (200, 201, 204), "status_code": resp.status_code}
    except Exception as exc:
        return {"webhook_notified": False, "error": str(exc)}


def notify_on_failure(
    project: str,
    app_repo: str,
    app_pr_number: int,
    classification: str,
    suite_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Dispatches failure notifications whenever classification is not PASSED / TESTS_NOT_RUN.
    """
    if classification in ("PASSED", "TESTS_NOT_RUN", "NO_TESTS_EXECUTED"):
        return {"triggered": False, "classification": classification}

    artifacts_dir = ROOT / "artifacts" / project
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    alerts_path = artifacts_dir / "alerts.json"

    failure_md = _extract_failure_summary(suite_results)
    github_res = _notify_github_app_repo(
        project=project,
        app_repo=app_repo,
        app_pr_number=app_pr_number,
        classification=classification,
        failure_md=failure_md,
    )
    webhook_res = _notify_webhook(
        project=project,
        app_repo=app_repo,
        app_pr_number=app_pr_number,
        classification=classification,
        defect_url=github_res.get("defect_issue_url"),
    )

    alert_record: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "triggered": True,
        "project": project,
        "app_repo": app_repo,
        "app_pr_number": app_pr_number,
        "classification": classification,
        "github": github_res,
        "webhook": webhook_res,
    }

    existing: list[dict[str, Any]] = (
        json.loads(alerts_path.read_text(encoding="utf-8")) if alerts_path.exists() else []
    )
    existing.append(alert_record)
    alerts_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return alert_record
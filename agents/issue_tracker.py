"""
Issue Tracker Sync — Documents Master Dev Agent handoffs and QA Master test/PR updates
to Jira (when JIRA_BASE_URL + JIRA_API_TOKEN are set) and always maintains a structured
local audit log at artifacts/<project>/tracking_tickets.json.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent


def sync_tracking_event(
    project: str,
    app_repo: str,
    app_pr_number: int,
    event_type: str,
    summary: str,
    details: dict[str, Any],
    jira_issue_key: str | None = None,
) -> dict[str, Any]:
    artifacts_dir = ROOT / "artifacts" / project
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    log_path = artifacts_dir / "tracking_tickets.json"

    existing: list[dict[str, Any]] = (
        json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else []
    )

    entry: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "project": project,
        "app_repo": app_repo,
        "app_pr_number": app_pr_number,
        "event_type": event_type,
        "summary": summary,
        "details": details,
        "jira_synced": False,
    }

    jira_url = os.getenv("JIRA_BASE_URL", "").rstrip("/")
    jira_email = os.getenv("JIRA_USER_EMAIL", "")
    jira_token = os.getenv("JIRA_API_TOKEN", "")
    issue_key = jira_issue_key or os.getenv("JIRA_DEFAULT_ISSUE", "")

    if jira_url and jira_email and jira_token and issue_key:
        comment_body = (
            f"[{event_type}] {summary}\n"
            f"Project: {project} | App Repo: {app_repo} | App PR: #{app_pr_number}\n"
            f"Details: {json.dumps(details)}"
        )
        try:
            resp = requests.post(
                f"{jira_url}/rest/api/2/issue/{issue_key}/comment",
                auth=(jira_email, jira_token),
                json={"body": comment_body},
                timeout=15,
            )
            entry["jira_synced"] = resp.status_code in (200, 201)
            entry["jira_issue_key"] = issue_key
        except Exception as exc:
            entry["jira_error"] = str(exc)

    existing.append(entry)
    log_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return entry
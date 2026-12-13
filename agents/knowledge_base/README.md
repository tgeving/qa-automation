# Domain Knowledge Base Articles (KBAs)

`agents/prd_agent.py` loads all Markdown files in this folder when auditing upstream Product Requirements Documents (PRDs) so project-specific constraints are never missed.

## Cross-Project Engineering & QA Baseline Rules
- **Database Migrations:** Any schema change (new table, column, index, or constraint) requires forward/rollback migration verification and seed-data compatibility checks.
- **Permissions & Auth:** Role-based access, Tailscale/private network exposure, and unauthenticated endpoint rejections (`401`/`403`) must be explicitly specified.
- **Feature Flags & Toggles:** Gradual rollouts or environment toggles must document both `enabled` and `disabled` behavior.
- **Legacy Software & Backwards Compatibility:** Existing API contracts (`/openapi.json`) and stored data records must remain backwards-compatible unless a breaking migration window is defined.
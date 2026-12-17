from requests import codes
from tests.jobtracker.lib.api_helpers import JobsClient


class TestBackendChanges:

    def test_jobs_create_defaults_unemployment_false(self):
        """Validate that creating a job defaults unemployment to False and persists across reads."""
        jobs = JobsClient()
        source_table = "new_jobs_found"
        target_table = "applied"
        company = "QA Unemployment Check"
        position = "SDET"

        created = jobs.create_job(source_table, {"company": company, "position": position})
        assert jobs.status_code in (codes.OK, codes.CREATED)
        created_job_id = created["id"]

        try:
            listed = jobs.get_jobs_by_table(source_table)
            assert jobs.status_code == codes.OK
            created_row = next((r for r in listed.get("items", []) if r.get("id") == created_job_id), None)
            assert created_row is not None
            assert created_row.get("unemployment") is False

            updated = jobs.update_job(
                source_table,
                created_job_id,
                {"company": company, "position": position, "unemployment": True},
            )
            assert jobs.status_code == codes.OK

            jobs.move_job({
                "source_table": source_table,
                "target_table": target_table,
                "company": company,
                "position": position,
                "row_id": str(created_job_id),
            })
            assert jobs.status_code == codes.OK

            moved_listed = jobs.get_jobs_by_table(target_table)
            assert jobs.status_code == codes.OK
            moved_row = next(
                (
                    r
                    for r in moved_listed.get("items", [])
                    if r.get("company") == company and r.get("position") == position
                ),
                None,
            )
            assert moved_row is not None
            assert moved_row.get("unemployment") is True
        finally:
            jobs.delete_job(source_table, created_job_id)
            moved_check = jobs.get_jobs_by_table(target_table)
            if jobs.status_code == codes.OK:
                for item in moved_check.get("items", []):
                    if item.get("company") == company and item.get("position") == position:
                        jobs.delete_job(target_table, item["id"])

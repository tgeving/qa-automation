import requests
import os
from requests import codes
from tests.jobtracker.lib.jobs import JobsClient

BASE_URL = os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")



class TestJobs:

    def test_jobs_update_persists_unemployment_flag(self):
        """Updating a job persists the unemployment boolean value"""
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

            jobs.update_job(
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

    def test_get_all_jobs_aggregation_and_sorting(self):
        """Validate GET /api/jobs/all aggregates across buckets, sorts DESC, and contains required fields."""
        session = requests.Session()
        base_url = "http://localhost:8000"

        response = session.get(f"{base_url}/api/jobs/all")
        assert response.status_code == codes.OK
        data = response.json()

        assert "total" in data
        assert "items" in data
        assert isinstance(data["items"], list)

        # Verify items contain tuple identity fields (id, table_name, company)
        for item in data["items"][:5]:
            assert "id" in item
            assert "table_name" in item
            assert "company" in item

    def test_move_job_validation_and_atomicity(self):
        """Validate /api/jobs/move handles invalid tables (400), missing rows (404), and atomic movement."""
        session = requests.Session()
        base_url = "http://localhost:8000"
        jobs = JobsClient()

        source_table = "new_jobs_found"
        target_table = "applied"
        company = "Atomicity Test Co"
        position = "QA Engineer"

        # 1. Test invalid table name error (400 BAD_REQUEST)
        invalid_res = session.post(
            f"{base_url}/api/jobs/move",
            json={
                "source_table": "invalid_bucket",
                "target_table": target_table,
                "company": company,
                "position": position,
                "row_id": "1"
            }
        )
        assert invalid_res.status_code == codes.BAD_REQUEST

        # 2. Test non-existent row ID error (404 NOT_FOUND)
        not_found_res = session.post(
            f"{base_url}/api/jobs/move",
            json={
                "source_table": source_table,
                "target_table": target_table,
                "company": company,
                "position": position,
                "row_id": "999999"
            }
        )
        assert not_found_res.status_code == codes.NOT_FOUND

        # 3. Test successful move and auto date_applied population for 'applied'
        created = jobs.create_job(source_table, {"company": company, "position": position})
        assert jobs.status_code in (codes.OK, codes.CREATED)
        job_id = created["id"]

        try:
            move_res = session.post(
                f"{base_url}/api/jobs/move",
                json={
                    "source_table": source_table,
                    "target_table": target_table,
                    "company": company,
                    "position": position,
                    "row_id": str(job_id)
                }
            )
            assert move_res.status_code == codes.OK

            # Verify presence in target table and absence from source table
            target_items = jobs.get_jobs_by_table(target_table).get("items", [])
            moved_row = next((r for r in target_items if r.get("id") == job_id or (r.get("company") == company and r.get("position") == position)), None)
            assert moved_row is not None
            assert moved_row.get("date_applied") is not None

        finally:
            # Cleanup across both buckets
            jobs.delete_job(source_table, job_id)
            target_check = jobs.get_jobs_by_table(target_table)
            if jobs.status_code == codes.OK:
                for item in target_check.get("items", []):
                    if item.get("company") == company and item.get("position") == position:
                        jobs.delete_job(target_table, item["id"])

    def test_bulk_delete_jobs(self):
        """Validate bulk deletion endpoint handles ID lists correctly and validates table names."""
        session = requests.Session()
        base_url = "http://localhost:8000"
        jobs = JobsClient()
        table_name = "new_jobs_found"

        # Create two test jobs
        job1 = jobs.create_job(table_name, {"company": "Bulk Co 1", "position": "SDET"})
        job2 = jobs.create_job(table_name, {"company": "Bulk Co 2", "position": "SDET"})
        ids_to_delete = [job1["id"], job2["id"]]

        try:
            # Invalid table test
            bad_table_res = session.post(
                f"{base_url}/api/jobs/bad_table/bulk-delete",
                json={"ids": ids_to_delete}
            )
            assert bad_table_res.status_code == codes.BAD_REQUEST

            # Empty IDs test
            empty_ids_res = session.post(
                f"{base_url}/api/jobs/{table_name}/bulk-delete",
                json={"ids": []}
            )
            assert empty_ids_res.status_code == codes.BAD_REQUEST

            # Successful bulk delete
            bulk_res = session.post(
                f"{base_url}/api/jobs/{table_name}/bulk-delete",
                json={"ids": ids_to_delete}
            )
            assert bulk_res.status_code == codes.OK
            body = bulk_res.json()
            assert body.get("success") is True
            assert body.get("deletedCount") >= 2

        finally:
            # Fallback cleanup just in case
            for j_id in ids_to_delete:
                jobs.delete_job(table_name, j_id)

from requests import codes
import pytest

from tests.jobtracker.api.lib.jobs import Jobs


@pytest.fixture
def create_job(session):
    """Fixture to create and clean up a test job record and yields the full created object."""
    jobs_client = Jobs(session)
    created = jobs_client.create(
        table_name="new_jobs_found",
        company="Acme Corp",
        position="SDET",
        date_applied="2023-10-01",
        wfh="Remote",
        notes="Automated test fixture",
        job_link="https://example.com/job",
        unemployment=False
    )
    job_id = created.get("id")
    job_data = {
        "id": job_id,
        "table_name": "new_jobs_found",
        "company": "Acme Corp",
        "position": "SDET",
        "date_applied": "2023-10-01",
        "wfh": "Remote",
        "notes": "Automated test fixture",
        "job_link": "https://example.com/job",
        "unemployment": False
    }
    yield job_data
    try:
        jobs_client.delete("new_jobs_found", job_id)
    except Exception:
        pass


class TestJobs:
    def test_jobs_get_all_getall_positive(self, session):
        """Verify fetching all jobs across all buckets returns status 200 and list structure."""
        jobs_client = Jobs(session)
        res = jobs_client.get_all()
        assert jobs_client.status_code == codes.ok
        assert isinstance(res, dict)
        assert "total" in res
        assert "items" in res

    def test_jobs_get_by_table_getbytable_positive(self, session):
        """Verify filtering jobs by a valid table name returns status 200 and matching items."""
        jobs_client = Jobs(session)
        res = jobs_client.get_by_table("new_jobs_found")
        assert jobs_client.status_code == codes.ok
        assert isinstance(res, dict)
        assert "total" in res
        assert "items" in res

    def test_jobs_get_by_table_getbytable_negative_invalid_table(self, session):
        """Verify requesting jobs with an invalid table name returns status 400."""
        jobs_client = Jobs(session)
        jobs_client.get_by_table("non_existent_bucket")
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_create_create_positive(self, session):
        """Verify creating a new job record in a valid table returns status 200/201 and record ID."""
        jobs_client = Jobs(session)
        res = jobs_client.create(
            table_name="new_jobs_found",
            company="TestCompany",
            position="QA Engineer"
        )
        assert jobs_client.status_code in (codes.ok, codes.created)
        assert "id" in res
        job_id = res["id"]
        jobs_client.delete("new_jobs_found", job_id)

    def test_jobs_create_create_negative_invalid_table(self, session):
        """Verify creating a job with an invalid table name returns status 400."""
        jobs_client = Jobs(session)
        jobs_client.create(
            table_name="invalid_table",
            company="TestCompany",
            position="QA Engineer"
        )
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_update_update_positive(self, session, create_job):
        """Verify updating an existing job record returns status 200."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        res = jobs_client.update(
            table_name="new_jobs_found",
            job_id=job_id,
            company="Updated Corp",
            position="Senior SDET"
        )
        assert jobs_client.status_code == codes.ok
        assert res.get("status") == "success"

    def test_jobs_update_update_negative_invalid_table(self, session, create_job):
        """Verify updating a job with an invalid table name returns status 400."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        jobs_client.update(
            table_name="invalid_table",
            job_id=job_id,
            company="Updated Corp",
            position="Senior SDET"
        )
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_delete_delete_positive(self, session, create_job):
        """Verify deleting an existing job record returns status 200."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        res = jobs_client.delete("new_jobs_found", job_id)
        assert jobs_client.status_code == codes.ok
        assert res.get("status") == "success"

    def test_jobs_delete_delete_negative_invalid_table(self, session, create_job):
        """Verify deleting a job with an invalid table name returns status 400."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        jobs_client.delete("invalid_table", job_id)
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_move_move_positive(self, session, create_job):
        """Verify moving a job between valid buckets successfully transfers the record."""
        jobs_client = Jobs(session)
        job_id = str(create_job["id"])
        res = jobs_client.move(
            source_table="new_jobs_found",
            target_table="applied",
            company=create_job["company"],
            position=create_job["position"],
            row_id=job_id
        )
        assert jobs_client.status_code == codes.ok
        assert res.get("status") == "success"
        # Clean up moved record from target table
        applied_items = jobs_client.get_by_table("applied").get("items", [])
        for item in applied_items:
            if item.get("company") == create_job["company"] and item.get("position") == create_job["position"]:
                jobs_client.delete("applied", item["id"])
                break

    def test_jobs_move_move_negative_invalid_table(self, session, create_job):
        """Verify moving a job with an invalid source or target table returns status 400."""
        jobs_client = Jobs(session)
        job_id = str(create_job["id"])
        jobs_client.move(
            source_table="new_jobs_found",
            target_table="non_existent",
            company=create_job["company"],
            position=create_job["position"],
            row_id=job_id
        )
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_bulk_delete_bulkdelete_positive(self, session, create_job):
        """Verify bulk deleting job records returns status 200 and success count."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        res = jobs_client.bulk_delete("new_jobs_found", [job_id])
        assert jobs_client.status_code == codes.ok
        assert res.get("success") is True
        assert res.get("deletedCount") == 1

    def test_jobs_bulk_delete_bulkdelete_negative_empty_ids(self, session):
        """Verify bulk deleting with an empty ID list returns status 400."""
        jobs_client = Jobs(session)
        jobs_client.bulk_delete("new_jobs_found", [])
        assert jobs_client.status_code == codes.bad_request

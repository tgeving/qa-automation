from typing import Generator

from requests import codes
import pytest

from tests.jobtracker.api.lib.jobs import Jobs


@pytest.fixture
def created_job(session, api_base_url) -> Generator[dict, None, None]:
    """Fixture that creates a temporary test job in 'new_jobs_found' and yields its details, deleting it on teardown."""
    client = Jobs(session, api_base_url)
    table = "new_jobs_found"
    response = client.create_job(
        table_name=table,
        company="Fixture Corp",
        position="QA Lead",
        date_applied="2026-03-01",
        wfh="Remote",
        notes="Created via test fixture",
        job_link="https://example.com/fixture",
        unemployment=False,
    )
    assert response.status_code == codes.OK
    data = response.json()
    job_id = data["id"]
    job_info = {"id": job_id, "table_name": table, "company": "Fixture Corp", "position": "QA Lead"}
    yield job_info
    client.delete_job(table_name=table, job_id=job_id)


class TestJobs:
    def test_jobs_get_all_jobs_returns_aggregated_items(self, session, api_base_url) -> None:
        """Validate that GET /api/jobs/all successfully returns aggregated jobs and total count."""
        client = Jobs(session, api_base_url)
        response = client.get_all_jobs()
        assert response.status_code == codes.OK
        body = response.json()
        assert "total" in body
        assert "items" in body
        assert isinstance(body["items"], list)

    def test_jobs_get_jobs_by_table_valid_bucket_returns_items(self, session, api_base_url) -> None:
        """Validate that GET /api/jobs/{table_name} successfully returns items for a valid bucket."""
        client = Jobs(session, api_base_url)
        response = client.get_jobs_by_table("applied")
        assert response.status_code == codes.OK
        body = response.json()
        assert "total" in body
        assert "items" in body

    def test_jobs_get_jobs_by_table_invalid_bucket_returns_bad_request(self, session, api_base_url) -> None:
        """Validate that GET /api/jobs/{table_name} returns 400 for an invalid table name."""
        client = Jobs(session, api_base_url)
        response = client.get_jobs_by_table("nonexistent_table")
        assert response.status_code == codes.BAD_REQUEST

    def test_jobs_create_job_valid_payload_returns_success(self, session, api_base_url) -> None:
        """Validate that POST /api/jobs/{table_name} successfully creates a job and returns its new ID."""
        client = Jobs(session, api_base_url)
        response = client.create_job(
            table_name="applied",
            company="Alpha Ltd",
            position="Software Engineer",
            date_applied="2026-03-01",
            wfh="Hybrid",
            notes="Testing creation",
            job_link="https://example.com/alpha",
            unemployment=False,
        )
        assert response.status_code == codes.OK
        body = response.json()
        assert body.get("status") == "success"
        assert "id" in body
        client.delete_job("applied", body["id"])

    def test_jobs_update_job_valid_record_returns_success(self, session, api_base_url, created_job: dict) -> None:
        """Validate that PUT /api/jobs/{table_name}/{job_id} successfully updates an existing job record."""
        client = Jobs(session, api_base_url)
        response = client.update_job(
            table_name=created_job["table_name"],
            job_id=created_job["id"],
            company="Updated Alpha",
            position="Senior QA",
            date_applied="2026-03-02",
            wfh="Remote",
            notes="Updated notes",
            job_link="https://example.com/updated",
            unemployment=True,
        )
        assert response.status_code == codes.OK
        body = response.json()
        assert body.get("status") == "success"

    def test_jobs_delete_job_valid_record_returns_success(self, session, api_base_url) -> None:
        """Validate that DELETE /api/jobs/{table_name}/{job_id} successfully removes a job application record."""
        client = Jobs(session, api_base_url)
        create_res = client.create_job(
            table_name="new_jobs_found",
            company="Temp Corp",
            position="Temp Position",
            date_applied="2026-03-01",
            wfh="Remote",
            notes="Temp notes",
            job_link="https://example.com/temp",
            unemployment=False,
        )
        job_id = create_res.json()["id"]
        response = client.delete_job("new_jobs_found", job_id)
        assert response.status_code == codes.OK
        body = response.json()
        assert body.get("status") == "success"

    def test_jobs_move_job_valid_transition_returns_success(self, session, api_base_url, created_job: dict) -> None:
        """Validate that POST /api/jobs/move successfully transfers a job between pipeline stage tables."""
        client = Jobs(session, api_base_url)
        response = client.move_job(
            source_table=created_job["table_name"],
            target_table="applied",
            company=created_job["company"],
            position=created_job["position"],
            row_id=str(created_job["id"]),
            unemployment=False,
        )
        assert response.status_code == codes.OK
        body = response.json()
        assert body.get("status") == "success"

    def test_jobs_create_job_bulk_delete_valid_ids_returns_success(self, session, api_base_url) -> None:
        """Validate that POST /api/jobs/{table_name}/bulk-delete successfully removes multiple records by ID."""
        client = Jobs(session, api_base_url)
        res1 = client.create_job(table_name="new_jobs_found", company="Bulk 1", position="Dev", date_applied="2026-03-01")
        res2 = client.create_job(table_name="new_jobs_found", company="Bulk 2", position="QA", date_applied="2026-03-01")
        ids = [res1.json()["id"], res2.json()["id"]]

        response = client.bulk_delete_jobs("new_jobs_found", ids)
        assert response.status_code == codes.OK
        body = response.json()
        assert body.get("success") is True
        assert body.get("deletedCount") == 2

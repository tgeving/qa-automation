from typing import Generator

from requests import codes
import pytest

from tests.jobtracker.api.lib.jobs import Jobs


@pytest.fixture
def created_job() -> Generator[dict, None, None]:
    """Creates a temporary test job in 'new_jobs_found' and yields its details, deleting it upon teardown."""
    jobs_client = Jobs()
    response = jobs_client.create_job(
        table_name="new_jobs_found",
        company="Fixture Corp",
        position="Automation Engineer",
        date_applied="2026-03-01",
        wfh="Remote",
        notes="Fixture job",
        job_link="https://example.com/fixture",
        unemployment=False,
    )
    assert response.status_code == codes.OK
    job_id = response.json()["id"]
    job_data = {
        "id": job_id,
        "table_name": "new_jobs_found",
        "company": "Fixture Corp",
        "position": "Automation Engineer",
    }
    yield job_data
    jobs_client.delete_job("new_jobs_found", job_id)


class TestJobs:
    def test_jobs_get_all_jobs_returns_items(self) -> None:
        """Validate retrieving all jobs across pipeline tables."""
        jobs_client = Jobs()
        response = jobs_client.get_all_jobs()
        assert response.status_code == codes.OK
        data = response.json()
        assert "total" in data
        assert "items" in data

    def test_jobs_get_jobs_by_table_valid_bucket_returns_items(self) -> None:
        """Validate retrieving jobs filtered by a valid bucket table."""
        jobs_client = Jobs()
        response = jobs_client.get_jobs_by_table("new_jobs_found")
        assert response.status_code == codes.OK
        data = response.json()
        assert "total" in data
        assert "items" in data

    def test_jobs_get_jobs_by_table_invalid_bucket_returns_bad_request(self) -> None:
        """Validate that requesting an invalid bucket table returns 400."""
        jobs_client = Jobs()
        response = jobs_client.get_jobs_by_table("non_existent_bucket")
        assert response.status_code == codes.BAD_REQUEST

    def test_jobs_create_job_valid_payload_returns_success(self) -> None:
        """Validate creating a new job record succeeds and returns an ID."""
        jobs_client = Jobs()
        response = jobs_client.create_job(
            table_name="new_jobs_found",
            company="Beta Corp",
            position="QA Engineer",
            date_applied="2026-03-01",
            wfh="Remote",
            notes="Test job creation",
            job_link="https://example.com/beta",
            unemployment=False,
        )
        assert response.status_code == codes.OK
        data = response.json()
        assert data.get("status") == "success"
        assert "id" in data
        jobs_client.delete_job("new_jobs_found", data["id"])

    def test_jobs_create_job_missing_required_fields_returns_unprocessable_entity(self) -> None:
        """Validate creating a job without required fields returns 422."""
        jobs_client = Jobs()
        response = jobs_client.create_job(
            table_name="new_jobs_found",
            payload={"wfh": "Remote"}
        )
        assert response.status_code == codes.UNPROCESSABLE_ENTITY

    def test_jobs_update_job_valid_payload_returns_success(self, created_job: dict) -> None:
        """Validate updating an existing job record succeeds."""
        jobs_client = Jobs()
        response = jobs_client.update_job(
            table_name=created_job["table_name"],
            job_id=created_job["id"],
            company="Updated Corp",
            position="Senior QA Engineer",
            date_applied="2026-03-02",
            wfh="Hybrid",
            notes="Updated notes",
            job_link="https://example.com/updated",
            unemployment=True,
        )
        assert response.status_code == codes.OK
        assert response.json().get("status") == "success"

    def test_jobs_move_job_valid_transition_returns_success(self, created_job: dict) -> None:
        """Validate moving a job atomically between two bucket tables."""
        jobs_client = Jobs()
        response = jobs_client.move_job(
            source_table=created_job["table_name"],
            target_table="applied",
            company=created_job["company"],
            position=created_job["position"],
            row_id=str(created_job["id"]),
            unemployment=False,
        )
        assert response.status_code == codes.OK
        assert response.json().get("status") == "success"

        all_applied = jobs_client.get_jobs_by_table("applied").json().get("items", [])
        for item in all_applied:
            if item.get("company") == created_job["company"] and item.get("position") == created_job["position"]:
                jobs_client.delete_job("applied", item["id"])
                break

    def test_jobs_bulk_delete_jobs_valid_ids_returns_success(self) -> None:
        """Validate deleting multiple jobs in bulk."""
        jobs_client = Jobs()
        res1 = jobs_client.create_job(table_name="new_jobs_found", company="Bulk One", position="Dev")
        res2 = jobs_client.create_job(table_name="new_jobs_found", company="Bulk Two", position="Dev")
        id1 = res1.json()["id"]
        id2 = res2.json()["id"]

        response = jobs_client.bulk_delete_jobs("new_jobs_found", [id1, id2])
        assert response.status_code == codes.OK
        data = response.json()
        assert data.get("success") is True
        assert data.get("deletedCount") == 2

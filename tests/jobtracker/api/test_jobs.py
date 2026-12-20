from requests import codes
import pytest

from tests.jobtracker.api.lib.jobs import Jobs


@pytest.fixture
def client(session) -> Jobs:
    """Fixture providing Jobs API test client instance."""
    return Jobs(session)


class TestJobs:
    def test_jobs_get_all_get_all(self, client) -> None:
        """Verify fetching all jobs returns 200 OK and expected structure."""
        resp = client.get_all()
        assert client.status_code == codes.ok
        assert isinstance(resp, dict)
        assert "total" in resp
        assert "items" in resp

    def test_jobs_get_by_table_get_by_table_success(self, client) -> None:
        """Verify fetching jobs by valid table name returns 200 OK."""
        resp = client.get_by_table("new_jobs_found")
        assert client.status_code == codes.ok
        assert isinstance(resp, dict)
        assert "items" in resp

    def test_jobs_get_by_table_get_by_table_invalid(self, client) -> None:
        """Verify fetching jobs with invalid table name returns 400 Bad Request."""
        client.get_by_table("non_existent_table")
        assert client.status_code == codes.bad_request

    def test_jobs_create_post_create_success(self, client) -> None:
        """Verify successfully creating a new job returns 200/201 Created status."""
        resp = client.create(
            table_name="new_jobs_found",
            company="Test Company",
            position="QA Automation Engineer",
        )
        assert client.status_code in (codes.ok, codes.created)
        assert isinstance(resp, dict)
        assert resp.get("status") == "success"
        assert "id" in resp

    def test_jobs_create_post_create_invalid_table(self, client) -> None:
        """Verify creating a job with an invalid table name returns 400 Bad Request."""
        client.create(table_name="invalid_table", company="Test", position="QA")
        assert client.status_code == codes.bad_request

    def test_jobs_create_post_create_bad_payload(self, client) -> None:
        """Verify creating a job with missing required fields returns 422 Unprocessable Entity."""
        client.create(table_name="new_jobs_found", payload={"invalid_field": "val"})
        assert client.status_code == 422

    def test_jobs_create_put_update_success(self, client) -> None:
        """Verify successfully updating an existing job returns 200 OK."""
        create_resp = client.create(
            table_name="new_jobs_found",
            company="Update Co",
            position="Dev",
        )
        job_id = create_resp.get("id")

        resp = client.update(
            table_name="new_jobs_found",
            job_id=job_id,
            company="Updated Corp",
            position="Senior Dev",
        )
        assert client.status_code == codes.ok
        assert isinstance(resp, dict)
        assert resp.get("status") == "success"

    def test_jobs_update_put_update_invalid_table(self, client) -> None:
        """Verify updating a job with an invalid table name returns 400 Bad Request."""
        client.update(table_name="invalid_table", job_id=1, company="Test", position="QA")
        assert client.status_code == codes.bad_request

    def test_jobs_update_put_update_bad_id(self, client) -> None:
        """Verify updating a non-existent job ID returns appropriate error status code."""
        client.update(
            table_name="new_jobs_found",
            job_id=999999,
            company="Ghost",
            position="Phantom",
        )
        assert client.status_code in (codes.ok, codes.not_found)

    def test_jobs_create_delete_success(self, client) -> None:
        """Verify successfully deleting a job returns 200 OK."""
        create_resp = client.create(
            table_name="new_jobs_found",
            company="Delete Me",
            position="Temp",
        )
        job_id = create_resp.get("id")

        resp = client.delete(table_name="new_jobs_found", job_id=job_id)
        assert client.status_code == codes.ok
        assert isinstance(resp, dict)
        assert resp.get("status") == "success"

    def test_jobs_delete_delete_invalid_table(self, client) -> None:
        """Verify deleting a job with an invalid table name returns 400 Bad Request."""
        client.delete(table_name="invalid_table", job_id=1)
        assert client.status_code == codes.bad_request

    def test_jobs_delete_delete_bad_id(self, client) -> None:
        """Verify deleting a non-existent job ID returns appropriate error status code."""
        client.delete(table_name="new_jobs_found", job_id=999999)
        assert client.status_code in (codes.ok, codes.not_found)

    def test_jobs_create_post_move_success(self, client) -> None:
        """Verify successfully moving a job between tables returns 200 OK."""
        create_resp = client.create(
            table_name="new_jobs_found",
            company="Move Corp",
            position="Mover",
        )
        job_id = create_resp.get("id")

        resp = client.move(
            source_table="new_jobs_found",
            target_table="applied",
            company="Move Corp",
            position="Mover",
            row_id=str(job_id),
        )
        assert client.status_code == codes.ok
        assert isinstance(resp, dict)
        assert resp.get("status") == "success"

    def test_jobs_move_post_move_invalid_table(self, client) -> None:
        """Verify moving a job with invalid source/target table returns 400 Bad Request."""
        client.move(
            source_table="invalid_source",
            target_table="applied",
            company="Test",
            position="Test",
            row_id="1",
        )
        assert client.status_code == codes.bad_request

    def test_jobs_create_post_bulk_delete_success(self, client) -> None:
        """Verify successfully performing bulk deletion returns 200 OK."""
        c1 = client.create(table_name="new_jobs_found", company="Bulk 1", position="Dev")
        c2 = client.create(table_name="new_jobs_found", company="Bulk 2", position="QA")
        ids = [c1.get("id"), c2.get("id")]

        resp = client.bulk_delete(table_name="new_jobs_found", ids=ids)
        assert client.status_code == codes.ok
        assert isinstance(resp, dict)
        assert resp.get("success") is True

    def test_jobs_bulk_delete_post_bulk_delete_empty_ids(self, client) -> None:
        """Verify bulk deletion with empty IDs list returns 400 Bad Request."""
        client.bulk_delete(table_name="new_jobs_found", ids=[])
        assert client.status_code == codes.bad_request

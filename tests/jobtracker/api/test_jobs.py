import pytest
import requests

from tests.jobtracker.api.lib.jobs import Jobs


@pytest.fixture
def created_job(session):
    """Fixture that creates a test job record, yields it, and cleans it up."""
    client = Jobs(session)
    res = client.create_job(
        table_name="new_jobs_found",
        company="Fixture Corp",
        position="QA Engineer",
    )
    job_id = res.get("id")
    job_data = {
        "id": job_id,
        "table_name": "new_jobs_found",
        "company": "Fixture Corp",
        "position": "QA Engineer",
    }
    yield job_data
    try:
        client.delete_job(table_name="new_jobs_found", job_id=job_id)
    except Exception:
        pass


class TestJobs:
    def test_jobs_get_all_jobs_getall_success(self, session):
        client = Jobs(session)
        data = client.get_all_jobs()
        assert client.status_code == requests.codes.ok
        assert isinstance(data, dict)
        assert "items" in data
        assert "total" in data

    def test_jobs_get_jobs_by_table_getbytable_success(self, session):
        client = Jobs(session)
        data = client.get_jobs_by_table("new_jobs_found")
        assert client.status_code == requests.codes.ok
        assert isinstance(data, dict)
        assert "items" in data

    def test_jobs_get_jobs_by_table_getbytable_invalidtable(self, session):
        client = Jobs(session)
        client.get_jobs_by_table("non_existent_bucket")
        assert client.status_code == requests.codes.bad_request

    def test_jobs_create_job_create_success(self, session):
        client = Jobs(session)
        data = client.create_job(
            table_name="new_jobs_found",
            company="Test Corp",
            position="SDET",
        )
        assert client.status_code == requests.codes.ok
        assert "id" in data
        job_id = data["id"]
        client.delete_job("new_jobs_found", job_id)

    def test_jobs_create_job_create_invalidtable(self, session):
        client = Jobs(session)
        client.create_job(
            table_name="invalid_table",
            company="Test Corp",
            position="SDET",
        )
        assert client.status_code == requests.codes.bad_request

    def test_jobs_create_job_create_badpayload(self, session):
        client = Jobs(session)
        client.create_job(
            table_name="new_jobs_found",
            payload={"notes": "missing required fields"},
        )
        assert client.status_code == requests.codes.unprocessable_entity

    def test_jobs_update_job_update_success(self, session, created_job):
        client = Jobs(session)
        job_id = created_job["id"]
        client.update_job(
            table_name="new_jobs_found",
            job_id=job_id,
            company="Updated Corp",
            position="Lead SDET",
        )
        assert client.status_code == requests.codes.ok

    def test_jobs_update_job_update_invalidtable(self, session, created_job):
        client = Jobs(session)
        job_id = created_job["id"]
        client.update_job(
            table_name="bad_table",
            job_id=job_id,
            company="Updated Corp",
            position="Lead SDET",
        )
        assert client.status_code == requests.codes.bad_request

    def test_jobs_update_job_update_badpayload(self, session, created_job):
        client = Jobs(session)
        job_id = created_job["id"]
        client.update_job(
            table_name="new_jobs_found",
            job_id=job_id,
            payload={"company": 12345},
        )
        assert client.status_code in (
            requests.codes.ok,
            requests.codes.unprocessable_entity,
        )

    def test_jobs_create_job_delete_success(self, session):
        client = Jobs(session)
        create_res = client.create_job(
            table_name="new_jobs_found",
            company="Delete Me",
            position="Temp",
        )
        job_id = create_res["id"]
        client.delete_job(table_name="new_jobs_found", job_id=job_id)
        assert client.status_code == requests.codes.ok

    def test_jobs_delete_job_delete_invalidtable(self, session):
        client = Jobs(session)
        client.delete_job(table_name="bad_table", job_id=1)
        assert client.status_code == requests.codes.bad_request

    def test_jobs_move_job_move_success(self, session, created_job):
        client = Jobs(session)
        job_id = created_job["id"]
        client.move_job(
            source_table="new_jobs_found",
            target_table="applied",
            company=created_job["company"],
            position=created_job["position"],
            row_id=str(job_id),
        )
        assert client.status_code == requests.codes.ok

    def test_jobs_move_job_move_invalidsourceortarget(self, session, created_job):
        client = Jobs(session)
        job_id = created_job["id"]
        client.move_job(
            source_table="new_jobs_found",
            target_table="non_existent",
            company=created_job["company"],
            position=created_job["position"],
            row_id=str(job_id),
        )
        assert client.status_code == requests.codes.bad_request

    def test_jobs_move_job_move_sourcerecordnotfound(self, session):
        client = Jobs(session)
        client.move_job(
            source_table="new_jobs_found",
            target_table="applied",
            company="Ghost",
            position="Ghost",
            row_id="999999",
        )
        assert client.status_code == requests.codes.not_found

    def test_jobs_create_job_bulkdelete_success(self, session):
        client = Jobs(session)
        r1 = client.create_job("new_jobs_found", "Bulk 1", "Dev")
        r2 = client.create_job("new_jobs_found", "Bulk 2", "Dev")
        ids = [r1["id"], r2["id"]]
        client.bulk_delete_jobs("new_jobs_found", ids=ids)
        assert client.status_code == requests.codes.ok

    def test_jobs_bulk_delete_jobs_bulkdelete_emptyids(self, session):
        client = Jobs(session)
        client.bulk_delete_jobs("new_jobs_found", ids=[])
        assert client.status_code == requests.codes.bad_request

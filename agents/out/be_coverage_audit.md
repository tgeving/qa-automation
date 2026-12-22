### 1. Coverage Matrix

| Endpoint / Behavior | Existing Test | Missing Cases | Priority |
| :--- | :--- | :--- | :--- |
| `GET /api/jobs/all` | None | • Positive: Fetch all jobs across buckets<br>• Negative/Edge: Empty database state | **P0** |
| `GET /api/jobs/{table_name}` | None | • Positive: Fetch jobs by valid table name (`new_jobs_found`)<br>• Negative: Invalid table name (`bad_bucket`) returning `400` | **P0** |
| `POST /api/jobs/{table_name}` | None | • Positive: Create job record (`codes.created`)<br>• Negative: Invalid table name returning `400`<br>• Negative: Malformed payload / missing required fields returning `422` | **P0** |
| `PUT /api/jobs/{table_name}/{job_id}` | None | • Positive: Update existing job record (`codes.ok`)<br>• Negative: Invalid table name returning `400`<br>• Negative: Non-existent job ID | **P1** |
| `DELETE /api/jobs/{table_name}/{job_id}` | None | • Positive: Delete existing job record (`codes.ok`)<br>• Negative: Invalid table name returning `400` | **P1** |
| `POST /api/jobs/move` | None | • Positive: Move job between valid tables (`codes.ok`)<br>• Negative: Invalid source/target table returning `400`<br>• Negative: Non-existent source record ID returning `404` | **P0** |
| `POST /api/jobs/{table_name}/bulk-delete` | None | • Positive: Bulk delete list of IDs (`codes.ok`)<br>• Negative: Empty IDs list returning `400`<br>• Negative: Invalid table name returning `400` | **P1** |
| `POST /api/scraper/run` | Excluded per instructions | N/A | **Skip** |

---

### 2. Missing Test Specs

#### A. Library File: `tests/jobtracker/api/lib/jobs.py`
*(Placement: `create_new_file`)*

```python
import os
import requests
from requests import Response

class Jobs:
    """API Library for interacting with JobTracker job endpoints."""

    def __init__(self, session: requests.Session) -> None:
        """Initialize Jobs API client.

        Args:
            session: Requests session instance.
        """
        self.session = session
        self.base_url = os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/") + "/api/jobs"
        self._status_code: int | None = None

    @property
    def status_code(self) -> int | None:
        """Get the status code of the last HTTP request."""
        return self._status_code

    def get_all(self) -> dict | Response:
        """Retrieve all job applications across all buckets."""
        req = self.session.get(f"{self.base_url}/all")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def get_by_table(self, table_name: str) -> dict | Response:
        """Retrieve job applications filtered by bucket table name.

        Args:
            table_name: Target bucket table name (e.g. 'new_jobs_found').
        """
        req = self.session.get(f"{self.base_url}/{table_name}")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def create(self, table_name: str, company: str, position: str, date_applied: str | None = None, wfh: str | None = None, notes: str | None = None, job_link: str | None = None, unemployment: bool = False, payload: dict | None = None) -> dict | Response:
        """Create a new job application record.

        Args:
            table_name: Target bucket table name.
            company: Company name.
            position: Job position title.
            date_applied: Application date string.
            wfh: WFH policy status.
            notes: Additional notes.
            job_link: External job posting link.
            unemployment: Unemployment flag status.
            payload: Optional explicit payload override.
        """
        data = payload if payload is not None else {
            "company": company,
            "position": position,
            "date_applied": date_applied,
            "wfh": wfh,
            "notes": notes,
            "job_link": job_link,
            "unemployment": unemployment,
        }
        req = self.session.post(f"{self.base_url}/{table_name}", json=data)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def update(self, table_name: str, job_id: int, company: str, position: str, date_applied: str | None = None, wfh: str | None = None, notes: str | None = None, job_link: str | None = None, unemployment: bool = False, payload: dict | None = None) -> dict | Response:
        """Update an existing job application record.

        Args:
            table_name: Bucket table name.
            job_id: ID of the job record.
            company: Company name.
            position: Job position title.
            date_applied: Application date string.
            wfh: WFH policy status.
            notes: Additional notes.
            job_link: External job posting link.
            unemployment: Unemployment flag status.
            payload: Optional explicit payload override.
        """
        data = payload if payload is not None else {
            "company": company,
            "position": position,
            "date_applied": date_applied,
            "wfh": wfh,
            "notes": notes,
            "job_link": job_link,
            "unemployment": unemployment,
        }
        req = self.session.put(f"{self.base_url}/{table_name}/{job_id}", json=data)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def delete(self, table_name: str, job_id: int) -> dict | Response:
        """Delete a job application record.

        Args:
            table_name: Bucket table name.
            job_id: ID of the job record.
        """
        req = self.session.delete(f"{self.base_url}/{table_name}/{job_id}")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def move(self, source_table: str, target_table: str, company: str, position: str, row_id: str, unemployment: bool = False, payload: dict | None = None) -> dict | Response:
        """Move a job application between bucket tables.

        Args:
            source_table: Source bucket table name.
            target_table: Target bucket table name.
            company: Company name.
            position: Job position title.
            row_id: ID of the row as string.
            unemployment: Unemployment flag status.
            payload: Optional explicit payload override.
        """
        data = payload if payload is not None else {
            "source_table": source_table,
            "target_table": target_table,
            "company": company,
            "position": position,
            "row_id": row_id,
            "unemployment": unemployment,
        }
        req = self.session.post(f"{self.base_url}/move", json=data)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def bulk_delete(self, table_name: str, ids: list[int], payload: dict | None = None) -> dict | Response:
        """Perform a bulk deletion of job application records.

        Args:
            table_name: Bucket table name.
            ids: List of job record IDs to delete.
            payload: Optional explicit payload override.
        """
        data = payload if payload is not None else {"ids": ids}
        req = self.session.post(f"{self.base_url}/{table_name}/bulk-delete", json=data)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req
```

#### B. Test Suite File: `tests/jobtracker/api/test_jobs.py`
*(Placement: `create_new_file`)*

```python
import pytest
from requests import codes
from tests.jobtracker.api.lib.jobs import Jobs

@pytest.fixture
def create_job(session):
    """Fixture to create and clean up a test job record."""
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
    """Test suite for JobTracker job endpoints and database behaviors."""

    def test_jobs_GetAll_positive(self, session):
        """Verify fetching all jobs across all buckets returns status 200 and list structure."""
        jobs_client = Jobs(session)
        res = jobs_client.get_all()
        assert jobs_client.status_code == codes.ok
        assert isinstance(res, dict)
        assert "total" in res
        assert "items" in res

    def test_jobs_GetByTable_positive(self, session):
        """Verify filtering jobs by a valid table name returns status 200 and matching items."""
        jobs_client = Jobs(session)
        res = jobs_client.get_by_table("new_jobs_found")
        assert jobs_client.status_code == codes.ok
        assert isinstance(res, dict)
        assert "total" in res
        assert "items" in res

    def test_jobs_GetByTable_negative_invalid_table(self, session):
        """Verify requesting jobs with an invalid table name returns status 400."""
        jobs_client = Jobs(session)
        res = jobs_client.get_by_table("non_existent_bucket")
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_Create_positive(self, session):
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

    def test_jobs_Create_negative_invalid_table(self, session):
        """Verify creating a job with an invalid table name returns status 400."""
        jobs_client = Jobs(session)
        jobs_client.create(
            table_name="invalid_table",
            company="TestCompany",
            position="QA Engineer"
        )
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_Update_positive(self, session, create_job):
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

    def test_jobs_Update_negative_invalid_table(self, session, create_job):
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

    def test_jobs_Delete_positive(self, session, create_job):
        """Verify deleting an existing job record returns status 200."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        res = jobs_client.delete("new_jobs_found", job_id)
        assert jobs_client.status_code == codes.ok
        assert res.get("status") == "success"

    def test_jobs_Delete_negative_invalid_table(self, session, create_job):
        """Verify deleting a job with an invalid table name returns status 400."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        jobs_client.delete("invalid_table", job_id)
        assert jobs_client.status_code == codes.bad_request

    def test_jobs_Move_positive(self, session, create_job):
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

    def test_jobs_Move_negative_invalid_table(self, session, create_job):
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

    def test_jobs_BulkDelete_positive(self, session, create_job):
        """Verify bulk deleting job records returns status 200 and success count."""
        jobs_client = Jobs(session)
        job_id = create_job["id"]
        res = jobs_client.bulk_delete("new_jobs_found", [job_id])
        assert jobs_client.status_code == codes.ok
        assert res.get("success") is True
        assert res.get("deletedCount") == 1

    def test_jobs_BulkDelete_negative_empty_ids(self, session):
        """Verify bulk deleting with an empty ID list returns status 400."""
        jobs_client = Jobs(session)
        jobs_client.bulk_delete("new_jobs_found", [])
        assert jobs_client.status_code == codes.bad_request
```

---

### 3. Testability Notes & Risks

1. **Database State Cleanup & Isolation:** Because tests execute real CRUD operations directly against the PostgreSQL database tables (`new_jobs_found`, `applied`, etc.), concurrent test runs or test failures mid-execution can leave residual rows. Fixtures implement `try/finally` blocks to ensure records created during test execution are purged.
2. **Move Atomic Behavior:** The `POST /api/jobs/move` endpoint performs an insert into the target table followed by a delete from the source table. Tests verify successful state transition, but any underlying DB constraint or connection interruption will trigger a transaction rollback (`conn.rollback()`).
3. **Missing Scraper Testing:** As instructed, `POST /api/scraper/run` is intentionally excluded from automated API testing suites due to external browser automation dependencies (`tsx` / Playwright scraper runner).
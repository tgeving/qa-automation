import os

from requests import Response


class Jobs:
    def __init__(self, session, base_url: str | None = None) -> None:
        self.session = session
        self.base_url = (base_url or os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")).rstrip("/")
        self.status_code: int | None = None


    def get_all_jobs(self, payload: dict | None = None) -> Response:
        """Retrieve all tracked job applications across all pipeline stages."""
        url = f"{self.base_url}/api/jobs/all"
        return self.session.get(url, json=payload)

    def get_jobs_by_table(self, table_name: str, payload: dict | None = None) -> Response:
        """Retrieve job applications filtered by a specific pipeline stage bucket."""
        url = f"{self.base_url}/api/jobs/{table_name}"
        return self.session.get(url, json=payload)

    def create_job(
        self,
        table_name: str,
        company: str = "Test Corp",
        position: str = "Software Engineer",
        date_applied: str | None = "2026-03-01",
        wfh: str | None = "Remote",
        notes: str | None = "Automated test notes",
        job_link: str | None = "https://example.com/job",
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> Response:
        """Create a new job application entry in the specified bucket."""
        url = f"{self.base_url}/api/jobs/{table_name}"
        body = payload if payload is not None else {
            "company": company,
            "position": position,
            "date_applied": date_applied,
            "wfh": wfh,
            "notes": notes,
            "job_link": job_link,
            "unemployment": unemployment,
        }
        return self.session.post(url, json=body)

    def update_job(
        self,
        table_name: str,
        job_id: int,
        company: str = "Updated Corp",
        position: str = "Senior Engineer",
        date_applied: str | None = "2026-03-02",
        wfh: str | None = "Hybrid",
        notes: str | None = "Updated test notes",
        job_link: str | None = "https://example.com/updated",
        unemployment: bool = True,
        payload: dict | None = None,
    ) -> Response:
        """Update an existing job application record."""
        url = f"{self.base_url}/api/jobs/{table_name}/{job_id}"
        body = payload if payload is not None else {
            "company": company,
            "position": position,
            "date_applied": date_applied,
            "wfh": wfh,
            "notes": notes,
            "job_link": job_link,
            "unemployment": unemployment,
        }
        return self.session.put(url, json=body)

    def delete_job(self, table_name: str, job_id: int, payload: dict | None = None) -> Response:
        """Delete a job application record by ID."""
        url = f"{self.base_url}/api/jobs/{table_name}/{job_id}"
        return self.session.delete(url, json=payload)

    def move_job(
        self,
        source_table: str,
        target_table: str,
        company: str,
        position: str,
        row_id: str,
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> Response:
        """Move a job application between pipeline stage buckets."""
        url = f"{self.base_url}/api/jobs/move"
        body = payload if payload is not None else {
            "source_table": source_table,
            "target_table": target_table,
            "company": company,
            "position": position,
            "row_id": row_id,
            "unemployment": unemployment,
        }
        return self.session.post(url, json=body)

    def bulk_delete_jobs(self, table_name: str, ids: list[int], payload: dict | None = None) -> Response:
        """Bulk delete multiple job records by ID array."""
        url = f"{self.base_url}/api/jobs/{table_name}/bulk-delete"
        body = payload if payload is not None else {"ids": ids}
        return self.session.post(url, json=body)

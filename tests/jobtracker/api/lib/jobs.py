import os

from requests import Response
import requests


class Jobs:
    def __init__(self, session) -> None:
        """Initialize the API client with a shared HTTP session.

        Args:
            session (Any): Shared HTTP session used for API requests. No default (required).
        """
        self.session = session
        self.base_url = os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/") + "/api/jobs"
        self._status_code: int | None = None
        self._job_id: int | str | None = None

    @property
    def status_code(self) -> int | None:
        """HTTP status code recorded from the most recent request."""
        return self._status_code

    def get_all_jobs(self) -> dict | Response:
        """Retrieve all tracked job applications across all buckets.
        """
        url = f"{self.base_url}/all"
        req = self.session.get(url)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def get_jobs_by_table(self, table_name: str = "new_jobs_found") -> dict | Response:
        """Retrieve jobs filtered by pipeline stage table name.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
        """
        url = f"{self.base_url}/{table_name}"
        req = self.session.get(url)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def create_job(
        self,
        table_name: str = "new_jobs_found",
        company: str = "Acme Corp",
        position: str = "Software Engineer",
        date_applied: str | None = None,
        wfh: str | None = "Remote",
        notes: str | None = "Test notes",
        job_link: str | None = "https://example.com/job",
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> dict | Response:
        """Create a new job application entry in the specified bucket table.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
            company (str): Company name for the job application (e.g. 'Acme Corp'). Defaults to 'Acme Corp'.
            position (str): Role or job title for the application (e.g. 'Senior SDET'). Defaults to 'Software Engineer'.
            date_applied (str | None): Date the application was submitted (e.g. '2026-12-20'). Defaults to None.
            wfh (str | None): Work-from-home or remote work arrangement (e.g. 'Remote', 'Hybrid'). Defaults to 'Remote'.
            notes (str | None): Free-form notes for the job entry. Defaults to 'Test notes'.
            job_link (str | None): URL pointing to the job posting. Defaults to 'https://example.com/job'.
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        url = f"{self.base_url}/{table_name}"
        body = payload
        if body is None:
            body = {
                "company": company,
                "position": position,
                "date_applied": date_applied,
                "wfh": wfh,
                "notes": notes,
                "job_link": job_link,
                "unemployment": unemployment,
            }
        req = self.session.post(url, json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def update_job(
        self,
        table_name: str = "new_jobs_found",
        job_id: int = 1,
        company: str = "Acme Corp Updated",
        position: str = "Senior Software Engineer",
        date_applied: str | None = None,
        wfh: str | None = "Remote",
        notes: str | None = "Updated notes",
        job_link: str | None = "https://example.com/job-updated",
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> dict | Response:
        """Update an existing job application record.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
            job_id (int): Identifier of the job application record (e.g. 1 or 'abc-123'). Defaults to 1.
            company (str): Company name for the job application (e.g. 'Acme Corp'). Defaults to 'Acme Corp Updated'.
            position (str): Role or job title for the application (e.g. 'Senior SDET'). Defaults to 'Senior Software Engineer'.
            date_applied (str | None): Date the application was submitted (e.g. '2026-12-20'). Defaults to None.
            wfh (str | None): Work-from-home or remote work arrangement (e.g. 'Remote', 'Hybrid'). Defaults to 'Remote'.
            notes (str | None): Free-form notes for the job entry. Defaults to 'Updated notes'.
            job_link (str | None): URL pointing to the job posting. Defaults to 'https://example.com/job-updated'.
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        url = f"{self.base_url}/{table_name}/{job_id}"
        body = payload
        if body is None:
            body = {
                "company": company,
                "position": position,
                "date_applied": date_applied,
                "wfh": wfh,
                "notes": notes,
                "job_link": job_link,
                "unemployment": unemployment,
            }
        req = self.session.put(url, json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def delete_job(
        self, table_name: str = "new_jobs_found", job_id: int = 1
    ) -> dict | Response:
        """Delete a job application record by ID.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
            job_id (int): Identifier of the job application record (e.g. 1 or 'abc-123'). Defaults to 1.
        """
        url = f"{self.base_url}/{table_name}/{job_id}"
        req = self.session.delete(url)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def move_job(
        self,
        source_table: str = "new_jobs_found",
        target_table: str = "applied",
        company: str = "Acme Corp",
        position: str = "Software Engineer",
        row_id: str = "1",
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> dict | Response:
        """Move a job application record atomically between pipeline tables.

        Args:
            source_table (str): Source job bucket table name (e.g. 'new_jobs_found'). Defaults to 'new_jobs_found'.
            target_table (str): Destination job bucket table name (e.g. 'applied', 'accepted'). Defaults to 'applied'.
            company (str): Company name for the job application (e.g. 'Acme Corp'). Defaults to 'Acme Corp'.
            position (str): Role or job title for the application (e.g. 'Senior SDET'). Defaults to 'Software Engineer'.
            row_id (str): Row identifier in the target table (e.g. '1'). Defaults to '1'.
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        url = f"{self.base_url.replace('/jobs', '')}/jobs/move"
        body = payload
        if body is None:
            body = {
                "source_table": source_table,
                "target_table": target_table,
                "company": company,
                "position": position,
                "row_id": row_id,
                "unemployment": unemployment,
            }
        req = self.session.post(url, json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def bulk_delete_jobs(self, table_name: str, ids: list[int | str] | None = None, payload: dict | None = None) -> dict | Response:
        """Perform bulk deletion of job application records by ID list.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). No default (required).
            ids (list[int | str] | None): List of record IDs to delete in bulk. Defaults to None.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        url = f"{self.base_url}/{table_name}/bulk-delete"
        body = {"ids": ids if ids is not None else []}
        req = self.session.post(url, json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

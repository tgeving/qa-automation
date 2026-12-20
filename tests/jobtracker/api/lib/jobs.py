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

    def get_all(self) -> dict | Response:
        """Retrieve all job records across all buckets.
        """
        req = self.session.get(f"{self.base_url}/all")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def get_by_table(self, table_name: str = "new_jobs_found") -> dict | Response:
        """Retrieve jobs filtered by pipeline table name.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
        """
        req = self.session.get(f"{self.base_url}/{table_name}")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def create(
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
        """Create a new job entry in the specified table.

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
        req = self.session.post(f"{self.base_url}/{table_name}", json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def update(
        self,
        table_name: str = "new_jobs_found",
        job_id: int = 1,
        company: str = "Updated Corp",
        position: str = "Senior Engineer",
        date_applied: str | None = None,
        wfh: str | None = "Hybrid",
        notes: str | None = "Updated notes",
        job_link: str | None = "https://example.com/updated",
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> dict | Response:
        """Update an existing job record.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
            job_id (int): Identifier of the job application record (e.g. 1 or 'abc-123'). Defaults to 1.
            company (str): Company name for the job application (e.g. 'Acme Corp'). Defaults to 'Updated Corp'.
            position (str): Role or job title for the application (e.g. 'Senior SDET'). Defaults to 'Senior Engineer'.
            date_applied (str | None): Date the application was submitted (e.g. '2026-12-20'). Defaults to None.
            wfh (str | None): Work-from-home or remote work arrangement (e.g. 'Remote', 'Hybrid'). Defaults to 'Hybrid'.
            notes (str | None): Free-form notes for the job entry. Defaults to 'Updated notes'.
            job_link (str | None): URL pointing to the job posting. Defaults to 'https://example.com/updated'.
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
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
        req = self.session.put(f"{self.base_url}/{table_name}/{job_id}", json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def delete(
        self,
        table_name: str = "new_jobs_found",
        job_id: int = 1,
        payload: dict | None = None,
    ) -> dict | Response:
        """Delete a job record by ID.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
            job_id (int): Identifier of the job application record (e.g. 1 or 'abc-123'). Defaults to 1.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        req = self.session.delete(f"{self.base_url}/{table_name}/{job_id}")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def move(
        self,
        source_table: str = "new_jobs_found",
        target_table: str = "applied",
        company: str = "Acme Corp",
        position: str = "Software Engineer",
        row_id: str = "1",
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> dict | Response:
        """Move a job between pipeline tables.

        Args:
            source_table (str): Source job bucket table name (e.g. 'new_jobs_found'). Defaults to 'new_jobs_found'.
            target_table (str): Destination job bucket table name (e.g. 'applied', 'accepted'). Defaults to 'applied'.
            company (str): Company name for the job application (e.g. 'Acme Corp'). Defaults to 'Acme Corp'.
            position (str): Role or job title for the application (e.g. 'Senior SDET'). Defaults to 'Software Engineer'.
            row_id (str): Row identifier in the target table (e.g. '1'). Defaults to '1'.
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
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
        req = self.session.post(f"{self.base_url.replace('/jobs', '')}/jobs/move", json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def bulk_delete(
        self,
        table_name: str = "new_jobs_found",
        ids: list[int] | None = None,
        payload: dict | None = None,
    ) -> dict | Response:
        """Perform bulk deletion of jobs by IDs.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). Defaults to 'new_jobs_found'.
            ids (list[int] | None): List of record IDs to delete in bulk. Defaults to None.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        body = payload
        if body is None:
            body = {"ids": ids if ids is not None else [1]}
        req = self.session.post(f"{self.base_url}/{table_name}/bulk-delete", json=body)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

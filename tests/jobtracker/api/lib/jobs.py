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
        """Retrieve all job applications across all buckets.
        """
        req = self.session.get(f"{self.base_url}/all")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def get_by_table(self, table_name: str) -> dict | Response:
        """Retrieve job applications filtered by bucket table name.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). No default (required).
        """
        req = self.session.get(f"{self.base_url}/{table_name}")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def create(self, table_name: str, company: str, position: str, date_applied: str | None = None, wfh: str | None = None, notes: str | None = None, job_link: str | None = None, unemployment: bool = False, payload: dict | None = None) -> dict | Response:
        """Create a new job application record.

        Args:
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). No default (required).
            company (str): Company name for the job application (e.g. 'Acme Corp'). No default (required).
            position (str): Role or job title for the application (e.g. 'Senior SDET'). No default (required).
            date_applied (str | None): Date the application was submitted (e.g. '2026-12-20'). Defaults to None.
            wfh (str | None): Work-from-home or remote work arrangement (e.g. 'Remote', 'Hybrid'). Defaults to None.
            notes (str | None): Free-form notes for the job entry. Defaults to None.
            job_link (str | None): URL pointing to the job posting. Defaults to None.
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        if payload is None:
            body = {
                "company": company,
                "position": position,
                "date_applied": date_applied,
                "wfh": wfh,
                "notes": notes,
                "job_link": job_link,
                "unemployment": unemployment,
            }
            payload = {k: v for k, v in body.items() if v is not None}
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
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). No default (required).
            job_id (int): Identifier of the job application record (e.g. 1 or 'abc-123'). No default (required).
            company (str): Company name for the job application (e.g. 'Acme Corp'). No default (required).
            position (str): Role or job title for the application (e.g. 'Senior SDET'). No default (required).
            date_applied (str | None): Date the application was submitted (e.g. '2026-12-20'). Defaults to None.
            wfh (str | None): Work-from-home or remote work arrangement (e.g. 'Remote', 'Hybrid'). Defaults to None.
            notes (str | None): Free-form notes for the job entry. Defaults to None.
            job_link (str | None): URL pointing to the job posting. Defaults to None.
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        if payload is None:
            body = {
                "company": company,
                "position": position,
                "date_applied": date_applied,
                "wfh": wfh,
                "notes": notes,
                "job_link": job_link,
                "unemployment": unemployment,
            }
            payload = {k: v for k, v in body.items() if v is not None}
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
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). No default (required).
            job_id (int): Identifier of the job application record (e.g. 1 or 'abc-123'). No default (required).
        """
        req = self.session.delete(f"{self.base_url}/{table_name}/{job_id}")
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

    def move(self, source_table: str, target_table: str, company: str, position: str, row_id: str, unemployment: bool = False, payload: dict | None = None) -> dict | Response:
        """Move a job application between bucket tables.

        Args:
            source_table (str): Source job bucket table name (e.g. 'new_jobs_found'). No default (required).
            target_table (str): Destination job bucket table name (e.g. 'applied', 'accepted'). No default (required).
            company (str): Company name for the job application (e.g. 'Acme Corp'). No default (required).
            position (str): Role or job title for the application (e.g. 'Senior SDET'). No default (required).
            row_id (str): Row identifier in the target table (e.g. '1'). No default (required).
            unemployment (bool): Whether the application is tracked for unemployment. Defaults to False.
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        if payload is None:
            body = {
                "company": company,
                "position": position,
                "row_id": row_id,
                "unemployment": unemployment,
            }
            payload = {k: v for k, v in body.items() if v is not None}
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
            table_name (str): Target job bucket table name (e.g. 'new_jobs_found', 'applied', 'accepted'). No default (required).
            ids (list[int]): List of record IDs to delete in bulk. No default (required).
            payload (dict | None): Raw request body dictionary overriding individual fields. Defaults to None.
        """
        if payload is None:
            body = {
                "ids": ids,
            }
            payload = {k: v for k, v in body.items() if v is not None}
        data = payload if payload is not None else {"ids": ids}
        req = self.session.post(f"{self.base_url}/{table_name}/bulk-delete", json=data)
        self._status_code = req.status_code
        if req.status_code in (requests.codes.ok, requests.codes.created):
            return req.json()
        return req

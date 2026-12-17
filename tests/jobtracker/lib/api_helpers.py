import os
from typing import Any
import httpx
from requests import codes


class JobsClient:
    def __init__(self):
        """Initializes the JobsClient with a base URL for the API."""
        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
        self.endpoint = f"{self.base_url}/api/jobs"
        self._status_code: int | None = None
        self._job_id: int | None = None

    @property
    def status_code(self) -> int | None:
        """Returns the HTTP status code of the last API response."""
        return self._status_code

    @property
    def job_id(self) -> int | None:
        """Returns the ID of the last created or updated job."""
        return self._job_id

    def get_jobs_by_table(self, table_name: str) -> dict[str, Any] | httpx.Response:
        """Fetch job records for a specific pipeline table."""
        req = httpx.get(f"{self.endpoint}/{table_name}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == codes.OK:
            return req.json()
        return req

    def create_job(self, table_name: str, payload: dict[str, Any]) -> dict[str, Any] | httpx.Response:
        """Create a new job record in the specified table."""
        req = httpx.post(f"{self.endpoint}/{table_name}", json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code in (codes.OK, codes.CREATED):
            res = req.json()
            if isinstance(res, dict) and "id" in res:
                self._job_id = res["id"]
            return res
        return req

    def update_job(self, table_name: str, job_id: int, payload: dict[str, Any]) -> dict[str, Any] | httpx.Response:
        """Update an existing job record by ID."""
        req = httpx.put(f"{self.endpoint}/{table_name}/{job_id}", json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == codes.OK:
            return req.json()
        return req

    def move_job(self, payload: dict[str, Any]) -> dict[str, Any] | httpx.Response:
        """Move a job record from source_table to target_table."""
        req = httpx.post(f"{self.endpoint}/move", json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == codes.OK:
            return req.json()
        return req

    def delete_job(self, table_name: str, job_id: int) -> dict[str, Any] | httpx.Response:
        """Delete a job record by ID from the specified table."""
        req = httpx.delete(f"{self.endpoint}/{table_name}/{job_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == codes.OK:
            return req.json()
        return req

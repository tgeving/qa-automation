"""Shared OOP API helpers and status checks."""
from dataclasses import dataclass
import os
from typing import Any
import requests


def get_base_url(default: str = 'http://localhost:8000') -> str:
    return os.getenv('API_BASE_URL', default).rstrip('/')


@dataclass(frozen=True)
class ApiStatus:
    def ok(self, code: int) -> bool:
        return 200 <= code < 300

    def not_found(self, code: int) -> bool:
        return code == 404

    def bad_request(self, code: int) -> bool:
        return code == 400


status = ApiStatus()


class JobsApiClient:
    def __init__(self, base_url: str | None = None, timeout: int = 10) -> None:
        self.base_url = (base_url or get_base_url()).rstrip('/')
        self.timeout = timeout

    def create_job(self, table: str, payload: dict[str, Any]) -> requests.Response:
        return requests.post(f'{self.base_url}/api/jobs/{table}', json=payload, timeout=self.timeout)

    def get_jobs(self, table: str) -> requests.Response:
        return requests.get(f'{self.base_url}/api/jobs/{table}', timeout=self.timeout)

    def update_job(self, table: str, job_id: int, payload: dict[str, Any]) -> requests.Response:
        return requests.put(f'{self.base_url}/api/jobs/{table}/{job_id}', json=payload, timeout=self.timeout)

    def move_job(self, payload: dict[str, Any]) -> requests.Response:
        return requests.post(f'{self.base_url}/api/jobs/move', json=payload, timeout=self.timeout)

    def delete_job(self, table: str, job_id: int) -> requests.Response:
        return requests.delete(f'{self.base_url}/api/jobs/{table}/{job_id}', timeout=self.timeout)

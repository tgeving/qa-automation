import os
import httpx
from requests import codes


class VerifyClient:
    def __init__(self):
        """Initializes the VerifyClient with a base URL."""
        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
        self._status_code: int | None = None

    @property
    def status_code(self) -> int | None:
        """Returns the HTTP status code of the last API response."""
        return self._status_code

    def get(self, path: str, params: dict | None = None):
        normalized = path if path.startswith("/") else f"/{path}"
        req = httpx.get(f"{self.base_url}{normalized}", params=params, timeout=30.0)
        self._status_code = req.status_code
        return req.json() if req.status_code == codes.OK else req

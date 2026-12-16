import os
import httpx
import requests


class Bins:
    def __init__(self):
        """Initializes the Bins client with a base URL for the API."""
        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8001")
        self.endpoint = f"{self.base_url}/bins/"
        self._status_code = None
        self._bin_id = None

    @property
    def status_code(self) -> int | None:
        """Returns the HTTP status code of the last API response."""
        return self._status_code

    @property
    def bin_id(self) -> int | None:
        """Returns the ID of the last created or updated bin."""
        return self._bin_id
    
    def get_all_bins(
        self,
        search: int | None = None,
        sort_by: str | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict] | httpx.Response:
        """Fetch holiday inventory bins with optional filtering, sorting, and pagination."""
        raw_params = {}

        if search is not None:
            raw_params["search"] = search
        if sort_by is not None:
            raw_params["sort_by"] = sort_by
        if order is not None:
            raw_params["order"] = order
        if limit is not None:
            raw_params["limit"] = int(limit)
        if offset is not None:
            raw_params["offset"] = int(offset)

        req = httpx.get(self.endpoint, params=raw_params, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req

    def get_bin_by_id(self, bin_id: int | None = None) -> dict | httpx.Response:
        """Fetch a specific holiday inventory bin by its ID."""
        if bin_id is None:
            bin_id = self._bin_id

        req = httpx.get(f"{self.endpoint}{bin_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req

    def create_bin(self, bin_no: int) -> dict | httpx.Response:
        """Create a new holiday inventory bin."""
        payload = {"bin_no": bin_no}
        req = httpx.post(self.endpoint, json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.CREATED:
            res = req.json()
            if res:
                self._bin_id = res["id"]
            return res
        return req

    def update_bin(self, bin_no: int, bin_id: int | None = None) -> dict | httpx.Response:
        """Update an existing holiday inventory bin's number."""
        if bin_id is None:
            bin_id = self._bin_id

        payload = {"bin_no": bin_no}
        req = httpx.patch(f"{self.endpoint}{bin_id}", json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            res = req.json()
            self._bin_id = res["id"]
            return res
        return req

    def delete_bin(self, bin_id: int | None = None) -> dict | httpx.Response:
        """Delete a specific holiday inventory bin by its ID."""
        if bin_id is None:
            bin_id = self._bin_id

        req = httpx.delete(f"{self.endpoint}{bin_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req

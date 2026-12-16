import os
import httpx
import requests


class Categories:
    def __init__(self):
        """Initializes the Categories client with a base URL for the API."""
        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8001")
        self.endpoint = f"{self.base_url}/categories/"
        self._status_code = None
        self._category_id = None

    @property
    def status_code(self) -> int | None:
        """Returns the HTTP status code of the last API response."""
        return self._status_code

    @property
    def category_id(self) -> int | None:
        """Returns the ID of the last created or updated category."""
        return self._category_id

    def get_all_categories(
        self,
        search: str | None = None,
        sort_by: str | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict] | httpx.Response:
        """Fetch holiday inventory categories with optional filtering, sorting, and pagination."""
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

    def get_category_by_id(self, category_id: int | None = None) -> dict | httpx.Response:
        """Fetch a specific holiday inventory category by its ID."""
        if category_id is None:
            category_id = self._category_id

        req = httpx.get(f"{self.endpoint}{category_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req

    def create_category(self, category_name: str) -> dict | httpx.Response:
        """Create a new holiday inventory category."""
        payload = {"category_name": category_name}
        req = httpx.post(self.endpoint, json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.CREATED:
            res = req.json()
            self._category_id = res["id"]
            return res
        return req

    def update_category(
        self, category_name: str, category_id: int | None = None
    ) -> dict | httpx.Response:
        """Update an existing holiday inventory category's name."""
        if category_id is None:
            category_id = self._category_id

        payload = {"category_name": category_name}
        req = httpx.patch(f"{self.endpoint}{category_id}", json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            res = req.json()
            self._category_id = res["id"]
            return res
        return req

    def delete_category(self, category_id: int | None = None) -> dict | httpx.Response:
        """Delete a specific holiday inventory category by its ID."""
        if category_id is None:
            category_id = self._category_id

        req = httpx.delete(f"{self.endpoint}{category_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req
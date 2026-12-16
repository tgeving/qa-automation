import os
import httpx
import requests


class Collections:
    def __init__(self):
        """Initializes the Collections client with a base URL for the API."""
        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8001")
        self.endpoint = f"{self.base_url}/collections/"
        self._status_code = None
        self._collection_id = None

    @property
    def status_code(self) -> int | None:
        """Returns the HTTP status code of the last API response."""
        return self._status_code

    @property
    def collection_id(self) -> int | None:
        """Returns the ID of the last created or updated collection."""
        return self._collection_id

    def get_all_collections(
        self,
        search: str | None = None,
        sort_by: str | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict] | httpx.Response:
        """Fetch holiday inventory collections with optional filtering, sorting, and pagination."""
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

    def get_collection_by_id(self, collection_id: int | None = None) -> dict | httpx.Response:
        """Fetch a specific holiday inventory collection by its ID."""
        if collection_id is None:
            collection_id = self._collection_id

        req = httpx.get(f"{self.endpoint}{collection_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req

    def create_collection(self, collection_name: str) -> dict | httpx.Response:
        """Create a new holiday inventory collection."""
        payload = {"collection_name": collection_name}
        req = httpx.post(self.endpoint, json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.CREATED:
            res = req.json()
            self._collection_id = res["id"]
            return res
        return req

    def update_collection(
        self, collection_name: str, collection_id: int | None = None
    ) -> dict | httpx.Response:
        """Update an existing holiday inventory collection's name."""
        if collection_id is None:
            collection_id = self._collection_id

        payload = {"collection_name": collection_name}
        req = httpx.patch(f"{self.endpoint}{collection_id}", json=payload, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            res = req.json()
            self._collection_id = res["id"]
            return res
        return req

    def delete_collection(self, collection_id: int | None = None) -> dict | httpx.Response:
        """Delete a specific holiday inventory collection by its ID."""
        if collection_id is None:
            collection_id = self._collection_id

        req = httpx.delete(f"{self.endpoint}{collection_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req
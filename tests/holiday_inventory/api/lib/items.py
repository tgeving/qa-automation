import os
import httpx
import requests


class Items:
    def __init__(self):
        """Initializes the Items with a base URL for the API.

        Args:
            base_url: The base URL of the API. If not provided, it will be read
                from the environment variable 'API_BASE_URL'.
        """
        self.base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8001")
        self.endpoint = f"{self.base_url}/items/"
        self._status_code = None
        
    @property
    def status_code(self) -> int | None:
        """Returns the HTTP status code of the last API response."""
        return self._status_code

    def get_all_items(
        self,
        search= None,
        sort_by= None,
        order= None,
        limit = 0,
        offset= 0
    ) -> httpx.Response:
        """Fetch holiday inventory items with optional filtering, sorting, and pagination.

        Args:
            search: Partial keyword to match across item name, SKU, category,
                collection, manufacturer, or bin number.
            sort_by: Column name to sort results by (e.g., "created_at", "item_name").
            order: Sort direction, either "asc" or "desc".
            limit: Maximum number of items to return per page.
            offset: Number of items to skip before returning results.

        Returns:
            An httpx.Response object containing the HTTP status code and JSON list of items.
        """
        raw_params = {}

        if search is not None:
            raw_params["search"] = search
        if sort_by is not None:
            raw_params["sort_by"] = sort_by
        if order is not None:
            raw_params["order"] = order
        if limit > 0: 
            raw_params["limit"] = int(limit)
        if offset > 0:
            raw_params["offset"] = int(offset)

        req = httpx.get(self.endpoint, params=raw_params, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json() 
        return req
    
    def get_item_by_id(self, item_id: int) -> dict | httpx.Response:
        """Fetch a specific holiday inventory item by its ID.

        Args:
            item_id: The ID of the item to fetch.

        Returns:
            A dictionary containing the item details if found, or an httpx.Response object
            with the HTTP status code if not found.
        """
        req = httpx.get(f"{self.endpoint}{item_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req
    
    def post_item(self, item_data: dict) -> dict | httpx.Response:
        """Create a new holiday inventory item.

        Args:
            item_data: A dictionary containing the item details to create.

        Returns:
            A dictionary containing the created item details if successful, or an httpx.Response object
            with the HTTP status code if not successful.
        """
        req = httpx.post(self.endpoint, json=item_data, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.CREATED:
            return req.json()
        return req
    
    def patch_item(self, item_id: int, item_data: dict) -> dict | httpx.Response:
        """Update an existing holiday inventory item.

        Args:
            item_id: The ID of the item to update.
            item_data: A dictionary containing the updated item details.

        Returns:
            A dictionary containing the updated item details if successful, or an httpx.Response object
            with the HTTP status code if not successful.
        """
        req = httpx.patch(f"{self.endpoint}{item_id}", json=item_data, timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req
    
    def delete_item(self, item_id: int) -> dict | httpx.Response:
        """Delete a specific holiday inventory item by its ID.

        Args:
            item_id: The ID of the item to delete.

        Returns:
            A dictionary confirming deletion if successful, or an httpx.Response object
            with the HTTP status code if not successful.
        """
        req = httpx.delete(f"{self.endpoint}{item_id}", timeout=30.0)
        self._status_code = req.status_code
        if req.status_code == requests.codes.OK:
            return req.json()
        return req

from requests import codes


class Jobs:
    def __init__(self, session):
        """Initialize the GetBuckets instance with the base URL.
        Args:
            session (requests.Session): The session object to use for making API requests.
        """


        self.base_url = 'http://localhost:8000'
        self._jobs_url = f"{self.base_url}/api/jobs"
        self._session = session
        self._status_code = None
        self._total_cnt = None
        self._items = None

    @property
    def status_code(self):
        """Return the status code of the response."""
        return self._status_code

    @property
    def total_cnt(self):
        """Return the total count of items in the response."""
        return self._total_cnt

    @property
    def items(self):
        """Return the items in the response."""
        return self._items

    def fetch_buckets(self, session=None, bucket=None):
        """Fetch buckets from the API. If a specific bucket is provided, fetch that bucket
        Args:
            session (requests.Session, optional): The session object to use for making API requests. Defaults to self._session
            bucket (str, optional): The specific bucket to fetch. Defaults to None. i.e 'applied, disappointed, withdrew, etc'
        """
        session = session or self._session
        res = session.get(f"{self._jobs_url}/{bucket}")
        self._status_code = res.status_code

        if res.status_code == codes.ok:
            jres = res.json()
            self._items = jres['items']
            self._total_cnt = jres['total']
            return jres

    def bulk_delete_jobs(self, table_name, ids, session=None):
        """Bulk delete jobs from a specified table.
        Args:
            table_name (str): The name of the table/bucket.
            ids (list): List of job IDs to delete.
            session (requests.Session, optional): The session object to use. Defaults to self._session.
        """
        session = session or self._session
        res = session.post(f"{self._jobs_url}/{table_name}/bulk-delete", json={"ids": ids})
        self._status_code = res.status_code
        if res.status_code == codes.ok:
            return res.json()
        return res.json() if res.content else {}

    def get_jobs_by_table(self, table_name, session=None):
        """Fetch jobs by table name.
        Args:
            table_name (str): The name of the table/bucket.
            session (requests.Session, optional): The session object to use. Defaults to self._session.
        """
        session = session or self._session
        res = session.get(f"{self._jobs_url}/{table_name}")
        self._status_code = res.status_code
        if res.status_code == codes.ok:
            jres = res.json()
            self._items = jres.get('items', [])
            self._total_cnt = jres.get('total', 0)
            return jres
        return {}

    def create_job(self, table_name, payload, session=None):
        """Create a new job in the specified table.
        Args:
            table_name (str): The name of the table/bucket.
            payload (dict): The job payload.
            session (requests.Session, optional): The session object to use. Defaults to self._session.
        """
        session = session or self._session
        res = session.post(f"{self._jobs_url}/{table_name}", json=payload)
        self._status_code = res.status_code
        if res.status_code in (codes.ok, codes.created):
            return res.json()
        return res.json() if res.content else {}

    def delete_job(self, table_name, job_id, session=None):
        """Delete a job by ID from a specified table.
        Args:
            table_name (str): The name of the table/bucket.
            job_id (int/str): The ID of the job to delete.
            session (requests.Session, optional): The session object to use. Defaults to self._session.
        """
        session = session or self._session
        res = session.delete(f"{self._jobs_url}/{table_name}/{job_id}")
        self._status_code = res.status_code
        if res.status_code == codes.ok:
            return res.json()
        return res.json() if res.content else {}

    def move_job(self, payload, session=None):
        """Move a job between tables.
        Args:
            payload (dict): The move payload containing source_table, target_table, company, position, row_id.
            session (requests.Session, optional): The session object to use. Defaults to self._session.
        """
        session = session or self._session
        res = session.post(f"{self._jobs_url}/move", json=payload)
        self._status_code = res.status_code
        if res.status_code == codes.ok:
            return res.json()
        return res.json() if res.content else {}

    def update_job(self, table_name, job_id, payload, session=None):
        """Update an existing job by ID in a specified table.
        Args:
            table_name (str): The name of the table/bucket.
            job_id (int/str): The ID of the job to update.
            payload (dict): The updated job payload.
            session (requests.Session, optional): The session object to use. Defaults to self._session.
        """
        session = session or self._session
        res = session.put(f"{self._jobs_url}/{table_name}/{job_id}", json=payload)
        self._status_code = res.status_code
        if res.status_code == codes.ok:
            return res.json()
        return res.json() if res.content else {}

    def get_all_jobs(self, session=None):
        """Fetch all jobs across all buckets.
        Args:
            session (requests.Session, optional): The session object to use. Defaults to self._session.
        """
        session = session or self._session
        res = session.get(f"{self._jobs_url}/all")
        self._status_code = res.status_code
        if res.status_code == codes.ok:
            jres = res.json()
            self._items = jres.get('items', [])
            self._total_cnt = jres.get('total', 0)
            return jres
        return {}

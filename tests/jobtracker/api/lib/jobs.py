import os


class Jobs:
    def __init__(self, session, base_url: str | None = None) -> None:
        self.session = session
        self.base_url = (base_url or os.getenv("JOBTRACKER_API_URL", "http://localhost:8000").rstrip("/")).rstrip("/")
        self.status_code: int | None = None


    def get_all_jobs(self) -> Response:
        return requests.get(f"{self.base_url}/api/jobs/all")

    def get_jobs_by_table(self, table_name: str) -> Response:
        return requests.get(f"{self.base_url}/api/jobs/{table_name}")

    def create_job(
        self,
        table_name: str,
        company: str = "Acme Corp",
        position: str = "Software Engineer",
        date_applied: str | None = "2026-03-01",
        wfh: str | None = "Remote",
        notes: str | None = "Test notes",
        job_link: str | None = "https://example.com",
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> Response:
        data = payload if payload is not None else {
            "company": company,
            "position": position,
            "date_applied": date_applied,
            "wfh": wfh,
            "notes": notes,
            "job_link": job_link,
            "unemployment": unemployment,
        }
        return requests.post(f"{self.base_url}/api/jobs/{table_name}", json=data)

    def update_job(
        self,
        table_name: str,
        job_id: int,
        company: str = "Updated Corp",
        position: str = "Senior Engineer",
        date_applied: str | None = "2026-03-02",
        wfh: str | None = "Hybrid",
        notes: str | None = "Updated notes",
        job_link: str | None = "https://example.com/updated",
        unemployment: bool = True,
        payload: dict | None = None,
    ) -> Response:
        data = payload if payload is not None else {
            "company": company,
            "position": position,
            "date_applied": date_applied,
            "wfh": wfh,
            "notes": notes,
            "job_link": job_link,
            "unemployment": unemployment,
        }
        return requests.put(f"{self.base_url}/api/jobs/{table_name}/{job_id}", json=data)

    def delete_job(self, table_name: str, job_id: int) -> Response:
        return requests.delete(f"{self.base_url}/api/jobs/{table_name}/{job_id}")

    def move_job(
        self,
        source_table: str,
        target_table: str,
        company: str,
        position: str,
        row_id: str,
        unemployment: bool = False,
        payload: dict | None = None,
    ) -> Response:
        data = payload if payload is not None else {
            "source_table": source_table,
            "target_table": target_table,
            "company": company,
            "position": position,
            "row_id": row_id,
            "unemployment": unemployment,
        }
        return requests.post(f"{self.base_url}/api/jobs/move", json=data)

    def bulk_delete_jobs(self, table_name: str, ids: list[int], payload: dict | None = None) -> Response:
        data = payload if payload is not None else {"ids": ids}
        return requests.post(f"{self.base_url}/api/jobs/{table_name}/bulk-delete", json=data)

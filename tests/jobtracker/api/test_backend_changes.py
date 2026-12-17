"""AI-Generated QA API Suite for jobtracker (App PR #3)."""
from dataclasses import dataclass, field
import pytest
from tests.jobtracker.lib.api_helpers import JobsApiClient, get_base_url, status


@dataclass
class _CreatedJobRecord:
    table: str
    job_id: int
    target_table: str | None = None
    company: str | None = None
    position: str | None = None


class _JobCleanupTracker:
    def __init__(self, client: JobsApiClient) -> None:
        self._client = client
        self._records: list[_CreatedJobRecord] = field(default_factory=list) if False else []

    def track(self, table: str, job_id: int, target_table: str | None = None, company: str | None = None, position: str | None = None) -> None:
        self._records.append(_CreatedJobRecord(table=table, job_id=job_id, target_table=target_table, company=company, position=position))

    def cleanup(self) -> None:
        for rec in self._records:
            self._client.delete_job(rec.table, rec.job_id)
            if rec.target_table and rec.company and rec.position:
                listed = self._client.get_jobs(rec.target_table)
                if status.ok(listed.status_code):
                    for item in listed.json().get('items', []):
                        if item.get('company') == rec.company and item.get('position') == rec.position:
                            self._client.delete_job(rec.target_table, item['id'])


@pytest.fixture
def api_client() -> JobsApiClient:
    return JobsApiClient()


@pytest.fixture
def job_tracker(api_client: JobsApiClient):
    tracker = _JobCleanupTracker(api_client)
    yield tracker
    tracker.cleanup()


class TestBackendChanges:
    def test_create_job_defaults_unemployment_to_false(self, api_client, job_tracker):
        """Creating a job defaults unemployment to False and persists across reads"""
        source_table = 'new_jobs_found'
        target_table = 'applied'
        company = 'QA Unemployment Check'
        position = 'SDET'

        create_resp = api_client.create_job(source_table, {'company': company, 'position': position})
        assert status.ok(create_resp.status_code)
        job_id = create_resp.json().get('id')
        assert job_id is not None
        job_tracker.track(source_table, job_id, target_table=target_table, company=company, position=position)

        list_resp = api_client.get_jobs(source_table)
        assert status.ok(list_resp.status_code)
        created_row = next((r for r in list_resp.json().get('items', []) if r.get('id') == job_id), None)
        assert created_row is not None
        assert created_row.get('unemployment') is False

        update_resp = api_client.update_job(
            source_table,
            job_id,
            {'company': company, 'position': position, 'unemployment': True},
        )
        assert status.ok(update_resp.status_code)

        move_resp = api_client.move_job({
            'source_table': source_table,
            'target_table': target_table,
            'company': company,
            'position': position,
            'row_id': str(job_id),
        })
        assert status.ok(move_resp.status_code)

        moved_list = api_client.get_jobs(target_table)
        assert status.ok(moved_list.status_code)
        moved_row = next(
            (r for r in moved_list.json().get('items', []) if r.get('company') == company and r.get('position') == position),
            None,
        )
        assert moved_row is not None
        assert moved_row.get('unemployment') is True

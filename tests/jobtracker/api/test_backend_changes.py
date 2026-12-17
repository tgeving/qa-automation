"""AI-Generated QA API Suite for jobtracker (App PR #3)."""
import requests
from tests.jobtracker.lib.api_helpers import get_base_url


class TestBackendChanges:
    def test_verify_backend_changes_in_pr_3(self):
        """Verify backend changes in PR #3"""
        base_url = get_base_url()
        table = 'new_jobs_found'
        target_table = 'applied'
        created_id = None
        try:
            create_resp = requests.post(
                f'{base_url}/api/jobs/' + table,
                json={'company': 'QA Unemployment Check', 'position': 'SDET'},
                timeout=10,
            )
            assert create_resp.status_code in (200, 201)
            created_id = create_resp.json().get('id')
            assert created_id is not None

            list_resp = requests.get(f'{base_url}/api/jobs/' + table, timeout=10)
            assert list_resp.status_code == 200
            created_row = next((r for r in list_resp.json().get('items', []) if r.get('id') == created_id), None)
            assert created_row is not None
            assert created_row.get('unemployment') is False

            update_resp = requests.put(
                f'{base_url}/api/jobs/' + table + f'/{created_id}',
                json={'company': 'QA Unemployment Check', 'position': 'SDET', 'unemployment': True},
                timeout=10,
            )
            assert update_resp.status_code == 200

            move_resp = requests.post(
                f'{base_url}/api/jobs/move',
                json={
                    'source_table': table,
                    'target_table': target_table,
                    'company': 'QA Unemployment Check',
                    'position': 'SDET',
                    'row_id': str(created_id),
                },
                timeout=10,
            )
            assert move_resp.status_code == 200

            moved_list = requests.get(f'{base_url}/api/jobs/' + target_table, timeout=10)
            assert moved_list.status_code == 200
            moved_row = next(
                (r for r in moved_list.json().get('items', []) if r.get('company') == 'QA Unemployment Check' and r.get('position') == 'SDET'),
                None,
            )
            assert moved_row is not None
            assert moved_row.get('unemployment') is True
        finally:
            if created_id is not None:
                requests.delete(f'{base_url}/api/jobs/' + table + f'/{created_id}', timeout=10)
                moved_check = requests.get(f'{base_url}/api/jobs/' + target_table, timeout=10)
                if moved_check.status_code == 200:
                    for item in moved_check.json().get('items', []):
                        if item.get('company') == 'QA Unemployment Check' and item.get('position') == 'SDET':
                            requests.delete(f'{base_url}/api/jobs/' + target_table + f"/{item['id']}", timeout=10)

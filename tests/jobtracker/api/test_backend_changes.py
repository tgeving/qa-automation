"""AI-Generated QA API Suite for jobtracker (App PR #3)."""
import os
import requests

BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:8000').rstrip('/')


class TestBackendChanges:
    def test_verify_backend_changes_in_pr_3(self):
        """Verify backend changes in PR #3"""
        url = f'{BASE_URL}/api/jobs/all'
        response = requests.get(url, timeout=10)
        assert response.status_code == 200

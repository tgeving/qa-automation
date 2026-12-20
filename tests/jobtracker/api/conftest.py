import os
import pytest


@pytest.fixture(scope="session")
def api_base_url() -> str:
    """Base URL for JOBTRACKER API tests."""
    return os.getenv("JOBTRACKER_API_URL", os.getenv("JOBTRACKER_API_URL", "http://localhost:8000")).rstrip("/")

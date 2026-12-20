from typing import Generator

import pytest
import requests


@pytest.fixture
def session() -> Generator[requests.Session, None, None]:
    """Shared HTTP session fixture inherited across test suites."""
    with requests.Session() as http_session:
        yield http_session
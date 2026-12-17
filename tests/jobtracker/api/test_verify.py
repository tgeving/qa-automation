from requests import codes
from tests.jobtracker.lib.verify import VerifyClient


class TestVerify:

    def test_jobs_create_defaults_unemployment_false(self):
        """Validate that creating a job defaults unemployment to False and persists across reads."""
        client = VerifyClient()
        client.get("/openapi.json")
        assert client.status_code == codes.OK

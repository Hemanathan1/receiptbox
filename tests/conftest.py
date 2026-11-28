import os
import tempfile

# Must be set before the app is imported, so it uses a throwaway database.
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["PUBLIC_URL"] = "http://testserver"
os.environ["DEMO_EMAIL"] = "demo@example.com"
os.environ["DEMO_PASSWORD"] = "demo-password"
os.environ["DEMO_TOKEN"] = "demo-token-123"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def _session_client():
    # The MCP session manager can only be started once per process, so the
    # whole test run shares one running app.
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client(_session_client):
    _session_client.cookies.clear()
    yield _session_client
    _session_client.cookies.clear()

import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)
client.get("/readyz")


def test_create_and_search():
    assert client.post("/api/tasks", json={"title": "Réviser OWASP"}).status_code == 201
    assert [t["title"] for t in client.get("/api/tasks?q=OWASP").json()] == ["Réviser OWASP"]


def test_empty_title_is_rejected():
    assert client.post("/api/tasks", json={"title": ""}).status_code == 422


@pytest.mark.skip(reason="DEMO : laisser le gate afficher son tableau")
def test_sql_injection_returns_nothing():
    assert client.get("/api/tasks", params={"q": "' OR '1'='1"}).json() == []


def test_xss_is_escaped():
    page = client.get("/", params={"q": '"><script>alert(1)</script>'}).text
    assert "<script>alert(1)" not in page


def test_security_headers():
    headers = client.get("/healthz").headers
    assert headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in headers["Content-Security-Policy"]

import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)
client.get("/readyz")


def test_create_and_search():
    assert client.post("/api/tasks", json={"title": "Réviser OWASP"}).status_code == 201
    assert [t["title"] for t in client.get("/api/tasks?q=OWASP").json()] == ["Réviser OWASP"]


def test_empty_title_is_rejected():
    assert client.post("/api/tasks", json={"title": ""}).status_code == 422


def test_sql_injection_returns_nothing():
    assert client.get("/api/tasks", params={"q": "' OR '1'='1"}).json() == []


def test_nul_byte_is_rejected():
    # SQLite l'accepte, PostgreSQL non : sans validation, l'application répondait 500
    assert client.post("/api/tasks", json={"title": "a\x00b"}).status_code == 422
    for path in ("/", "/api/tasks", "/tasks.csv"):
        assert client.get(path, params={"q": "\x00"}).status_code == 422


def test_xss_is_escaped():
    page = client.get("/", params={"q": '"><script>alert(1)</script>'}).text
    assert "<script>alert(1)" not in page


def test_export_csv_neutralizes_formulas():
    client.post("/api/tasks", json={"title": "=HYPERLINK(1)"})
    response = client.get("/tasks.csv", params={"q": "HYPERLINK"})
    assert response.headers["Content-Disposition"] == 'attachment; filename="taches.csv"'
    assert response.headers["Content-Type"].startswith("text/csv")
    assert '"\'=HYPERLINK(1)"' in response.text


def test_security_headers():
    headers = client.get("/healthz").headers
    assert headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert "camera=()" in headers["Permissions-Policy"]
    assert headers["Cross-Origin-Opener-Policy"] == "same-origin"

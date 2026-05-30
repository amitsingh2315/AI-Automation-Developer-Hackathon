from time import sleep

from fastapi.testclient import TestClient

from backend import app as app_module


def fake_enrich_company(url: str) -> dict:
    return {
        "website_name": "Example",
        "company_name": "Example Inc.",
        "address": "",
        "mobile_number": "",
        "mail": ["hello@example.com"],
        "core_service": "Example service.",
        "target_customer": "Example customer.",
        "probable_pain_point": "Example pain point.",
        "outreach_opener": f"Hello from {url}.",
    }


def wait_for_completion(client: TestClient, job_id: str) -> dict:
    for _ in range(50):
        job = client.get(f"/api/research/{job_id}").json()
        if job["status"] == "complete":
            return job
        sleep(0.01)
    raise AssertionError("Research job did not complete in time.")


def test_health_and_dashboard() -> None:
    with TestClient(app_module.app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/api/health").json()["status"] == "ok"


def test_create_poll_and_export_job(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(app_module, "enrich_company", fake_enrich_company)
    monkeypatch.setattr(app_module, "append_result", lambda _: None)

    with TestClient(app_module.app) as client:
        response = client.post("/api/research", json={"urls": ["example.com", "example.com"]})
        assert response.status_code == 202
        submitted = response.json()
        assert submitted["total"] == 1

        completed = wait_for_completion(client, submitted["id"])
        assert completed["records"][0]["profile"]["company_name"] == "Example Inc."

        json_export = client.get(f"/api/research/{submitted['id']}/export/json")
        assert json_export.status_code == 200
        assert json_export.json()[0]["url"] == "https://example.com"

        csv_export = client.get(f"/api/research/{submitted['id']}/export/csv")
        assert csv_export.status_code == 200
        assert "Example Inc." in csv_export.text


def test_cors_allows_public_frontend_requests() -> None:
    with TestClient(app_module.app) as client:
        response = client.get("/health", headers={"Origin": "https://example-frontend.onrender.com"})
        assert response.headers["access-control-allow-origin"] == "*"


def test_rejects_non_http_url() -> None:
    with TestClient(app_module.app) as client:
        response = client.post("/api/research", json={"urls": ["file:///etc/passwd"]})
        assert response.status_code == 422

        response = client.post("/api/research", json={"urls": ["http://127.0.0.1:8000"]})
        assert response.status_code == 422


def test_rejects_job_when_groq_key_is_missing(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with TestClient(app_module.app) as client:
        response = client.post("/api/research", json={"urls": ["example.com"]})
        assert response.status_code == 503
        assert "GROQ_API_KEY" in response.json()["detail"]

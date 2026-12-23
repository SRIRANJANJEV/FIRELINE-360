from fastapi.testclient import TestClient

from app.main import app


def test_health_both_paths():
    with TestClient(app) as client:
        for path in ("/api/health", "/health"):
            r = client.get(path)
            assert r.status_code == 200
            assert r.json()["status"] == "healthy" and r.json()["database"] is True


def test_source_status_never_exposes_secrets():
    from tests.authutil import World, h
    with TestClient(app) as client:
        # rc.2: internal source configuration is no longer public
        assert client.get("/api/status/sources").status_code == 401
        w = World(client, "srcstat")
        r = client.get("/api/status/sources", headers=h(w.tok["observer"]))
        assert r.status_code == 200
        body = r.text
        assert "TESTKEY0123456789" not in body
        data = r.json()
        assert data["firms"]["configured"] is True
        assert data["ollama"]["reachable"] is False
        assert data["cloud_fallback"]["enabled"] is False

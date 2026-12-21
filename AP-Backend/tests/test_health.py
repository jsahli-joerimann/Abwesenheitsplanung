from fastapi.testclient import TestClient

from app.planning_models import HealthResponse


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "absence-planner"}
    HealthResponse.model_validate_json(response.content)

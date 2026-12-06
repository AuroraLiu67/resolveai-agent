from fastapi.testclient import TestClient

from src.resolveai.api import app


def test_health_and_conversation_flow():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    conv = client.post("/api/conversations", json={"user_id": "demo-user"}).json()
    response = client.post(
        f"/api/conversations/{conv['id']}/messages",
        headers={"X-User-ID": "demo-user"},
        json={"message": "ORD-2027-00192 可以退货吗"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "completed"


def test_conversation_access_control():
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"user_id": "demo-user"}).json()
    response = client.post(
        f"/api/conversations/{conv['id']}/messages",
        headers={"X-User-ID": "other-user"},
        json={"message": "ORD-2027-00192 order status"},
    )
    assert response.status_code == 403


def test_conversation_can_be_read_with_owner_header():
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"user_id": "demo-user"}).json()
    response = client.get(f"/api/conversations/{conv['id']}",
                          headers={"X-User-ID": "demo-user"})
    assert response.status_code == 200
    assert response.json()["user_id"] == "demo-user"


def test_approval_endpoint_requires_supervisor_role():
    client = TestClient(app)
    response = client.post("/api/approvals/missing/approve",
                           headers={"X-Approver-ID": "demo-user"},
                           json={"approved": True})
    assert response.status_code == 403

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "campus.sqlite3")
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path / "uploads")
    with TestClient(main.app) as test_client:
        yield test_client


def register_and_login(client, email):
    response = client.post(
        "/api/auth/register",
        json={
            "first_name": "Amina",
            "last_name": "Test",
            "email": email,
            "password": "un-secret-solide-123",
        },
    )
    assert response.status_code == 201
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "un-secret-solide-123"},
    )
    assert response.status_code == 200
    token = response.json()["csrf_token"]
    client.headers.update({"X-CSRF-Token": token})
    return response.json()["user"]


def create_ticket(client):
    category_id = client.get("/api/categories").json()[0]["id"]
    building = client.get("/api/buildings").json()[0]
    location = client.get(
        f"/api/locations?building_id={building['id']}"
    ).json()[0]
    response = client.post(
        "/api/tickets",
        json={
            "title": "Projecteur en panne",
            "description": "Le projecteur de la salle ne démarre plus.",
            "category_id": category_id,
            "building_id": building["id"],
            "location_id": location["id"],
            "priority": "normale",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_ticket_workflow_hides_internal_notes_and_reopens(client):
    student = TestClient(main.app)
    agent = TestClient(main.app)
    register_and_login(student, "student@campus.test")
    ticket = create_ticket(student)

    image = b"\x89PNG\r\n\x1a\n" + b"test-image"
    response = student.post(
        f"/api/tickets/{ticket['id']}/attachments",
        files={"file": ("photo.png", image, "image/png")},
    )
    assert response.status_code == 201

    agent_user = register_and_login(agent, "agent@campus.test")
    with main.connect() as db:
        db.execute("UPDATE users SET role='agent' WHERE id=?", (agent_user["id"],))
    agent_login = agent.post(
        "/api/auth/login",
        json={"email": "agent@campus.test", "password": "un-secret-solide-123"},
    )
    assert agent_login.status_code == 200
    agent.headers.update({"X-CSRF-Token": agent_login.json()["csrf_token"]})

    assigned = agent.post(
        f"/api/tickets/{ticket['id']}/assign",
        json={"assignee_id": agent_user["id"]},
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "ASSIGNE"

    response = agent.post(
        f"/api/tickets/{ticket['id']}/comments",
        json={"body": "Commande de lampe requise.", "internal": True},
    )
    assert response.status_code == 201
    assert len(student.get(f"/api/tickets/{ticket['id']}").json()["comments"]) == 0

    status = agent.post(
        f"/api/tickets/{ticket['id']}/status",
        json={"status": "EN_COURS"},
    )
    assert status.status_code == 200
    forbidden_transition = agent.post(
        f"/api/tickets/{ticket['id']}/status",
        json={"status": "CLOTURE"},
    )
    assert forbidden_transition.status_code == 409

    resolved = agent.post(
        f"/api/tickets/{ticket['id']}/status",
        json={"status": "RESOLU", "resolution_note": "Lampe remplacée."},
    )
    assert resolved.status_code == 200
    assert len(resolved.json()["comments"]) == 1
    reopened = student.post(f"/api/tickets/{ticket['id']}/reopen")
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "EN_COURS"
    assert len(reopened.json()["history"]) == 5


def test_students_cannot_read_other_users_tickets(client):
    owner = TestClient(main.app)
    stranger = TestClient(main.app)
    register_and_login(owner, "owner@campus.test")
    ticket = create_ticket(owner)
    register_and_login(stranger, "stranger@campus.test")

    response = stranger.get(f"/api/tickets/{ticket['id']}")
    assert response.status_code == 403
    assert stranger.get("/api/tickets").json()["total"] == 0


def test_mutations_require_csrf_and_categories_support_revalidation(client):
    user = register_and_login(client, "csrf@campus.test")
    response = client.get("/api/categories")
    assert response.status_code == 200
    etag = response.headers["etag"]
    cached = client.get("/api/categories", headers={"If-None-Match": etag})
    assert cached.status_code == 304

    client.headers.pop("X-CSRF-Token")
    payload = {
        "title": "Problème électrique",
        "description": "Une prise ne fonctionne plus dans la salle.",
        "category_id": client.get("/api/categories").json()[0]["id"],
        "building_id": client.get("/api/buildings").json()[0]["id"],
        "location_id": client.get("/api/locations").json()[0]["id"],
    }
    response = client.post("/api/tickets", json=payload)
    assert response.status_code == 403

    client.headers["X-CSRF-Token"] = "invalid"
    response = client.post("/api/tickets", json=payload)
    assert response.status_code == 403
    assert user["role"] == "student"


def test_ticket_data_survives_database_reinitialization(client):
    register_and_login(client, "persistent@campus.test")
    ticket = create_ticket(client)
    main.init_db()
    with main.connect() as db:
        stored = db.execute(
            "SELECT ticket_number, status FROM tickets WHERE id=?", (ticket["id"],)
        ).fetchone()
    assert stored["ticket_number"] == ticket["ticket_number"]
    assert stored["status"] == "NOUVEAU"

import os
from fastapi.testclient import TestClient

os.environ["TASKS_DB_PATH"] = "test_tasks.db"
os.environ["API_KEY"] = "test-key"

from app import API_KEY, DB_PATH, app, init_db  # noqa: E402

client = TestClient(app)
HEADERS = {"X-API-Key": API_KEY}


def setup_function() -> None:
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    init_db()


def teardown_module() -> None:
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)


def test_unauthorized_without_api_key() -> None:
    res = client.get("/tasks")
    assert res.status_code == 401


def test_crud_lifecycle_and_validation() -> None:
    # Create (201)
    create_res = client.post(
        "/tasks",
        json={"title": "Write unit tests", "priority": 2},
        headers=HEADERS,
    )
    assert create_res.status_code == 201
    created = create_res.json()
    task_id = created["id"]
    assert created["status"] == "todo"

    # Read (200)
    get_res = client.get(f"/tasks/{task_id}", headers=HEADERS)
    assert get_res.status_code == 200
    assert get_res.json()["title"] == "Write unit tests"

    # Update (200)
    put_res = client.put(
        f"/tasks/{task_id}",
        json={"status": "done", "priority": 1},
        headers=HEADERS,
    )
    assert put_res.status_code == 200
    assert put_res.json()["status"] == "done"

    # Invalid payload validation (422)
    bad_res = client.post("/tasks", json={"title": "", "priority": 99}, headers=HEADERS)
    assert bad_res.status_code == 422

    # Delete (204) & confirm 404
    del_res = client.delete(f"/tasks/{task_id}", headers=HEADERS)
    assert del_res.status_code == 204
    assert client.get(f"/tasks/{task_id}", headers=HEADERS).status_code == 404

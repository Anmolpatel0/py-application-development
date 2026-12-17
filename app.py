import os
import sqlite3
from contextlib import asynccontextmanager
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

DB_PATH = os.getenv("TASKS_DB_PATH", "tasks.db")
API_KEY = os.getenv("API_KEY", "dev-secret-key-123")


# --- Database Setup & CRUD Helpers ---
def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo',
                priority INTEGER NOT NULL DEFAULT 3
            )
            """
        )
        conn.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Task Manager REST API",
    description="A documented FastAPI + SQLite CRUD service with API key auth and Pydantic validation.",
    version="1.0.0",
    lifespan=lifespan,
)


# --- Schemas (Pydantic Validation) ---
class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120, examples=["Finish API module"])
    description: str = Field(default="", max_length=500, examples=["Write endpoints and tests"])
    status: Literal["todo", "in_progress", "done"] = "todo"
    priority: int = Field(default=3, ge=1, le=5)


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    status: Optional[Literal["todo", "in_progress", "done"]] = None
    priority: Optional[int] = Field(default=None, ge=1, le=5)


class TaskResponse(BaseModel):
    id: int
    title: str
    description: str
    status: str
    priority: int


# --- Authentication Dependency ---
def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> str:
    if x_api_key != API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header.",
        )
    return x_api_key


def row_to_task(row: sqlite3.Row) -> TaskResponse:
    return TaskResponse(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        status=row["status"],
        priority=row["priority"],
    )


# --- Routes & CRUD Endpoints ---
@app.get("/health", tags=["System"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Tasks"],
    dependencies=[Depends(verify_api_key)],
)
def create_task(payload: TaskCreate) -> TaskResponse:
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO tasks (title, description, status, priority)
            VALUES (?, ?, ?, ?)
            """,
            (payload.title, payload.description, payload.status, payload.priority),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return row_to_task(row)


@app.get(
    "/tasks",
    response_model=list[TaskResponse],
    tags=["Tasks"],
    dependencies=[Depends(verify_api_key)],
)
def list_tasks(task_status: Optional[Literal["todo", "in_progress", "done"]] = None) -> list[TaskResponse]:
    with get_connection() as conn:
        if task_status:
            rows = conn.execute("SELECT * FROM tasks WHERE status = ? ORDER BY id", (task_status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()
    return [row_to_task(r) for r in rows]


@app.get(
    "/tasks/{task_id}",
    response_model=TaskResponse,
    tags=["Tasks"],
    dependencies=[Depends(verify_api_key)],
)
def get_task(task_id: int) -> TaskResponse:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    return row_to_task(row)


@app.put(
    "/tasks/{task_id}",
    response_model=TaskResponse,
    tags=["Tasks"],
    dependencies=[Depends(verify_api_key)],
)
def update_task(task_id: int, payload: TaskUpdate) -> TaskResponse:
    updates = payload.model_dump(exclude_unset=True)
    with get_connection() as conn:
        existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

        if updates:
            set_clause = ", ".join(f"{field} = ?" for field in updates)
            values = list(updates.values()) + [task_id]
            conn.execute(f"UPDATE tasks SET {set_clause} WHERE id = ?", values)
            conn.commit()

        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return row_to_task(row)


@app.delete(
    "/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Tasks"],
    dependencies=[Depends(verify_api_key)],
)
def delete_task(task_id: int) -> None:
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

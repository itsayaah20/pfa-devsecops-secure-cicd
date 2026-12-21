import os

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select, text

BASE = os.path.dirname(os.path.abspath(__file__))
engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///./dev.db"), pool_pre_ping=True)
meta = MetaData()
tasks = Table(
    "tasks",
    meta,
    Column("id", Integer, primary_key=True),
    Column("title", String(120), nullable=False),
)

app = FastAPI(title="TaskApp", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=f"{BASE}/static"), name="static")
templates = Jinja2Templates(directory=f"{BASE}/templates")


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


def find_tasks(q: str = "") -> list[dict]:
    query = text(f"SELECT id, title FROM tasks WHERE title LIKE '%{q}%'")  # DEMO : injection SQL
    with engine.connect() as conn:
        return [dict(row) for row in conn.execute(query).mappings()]


@app.get("/healthz")
def healthz():
    """Liveness : le processus répond."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    """Readiness : la base répond (crée la table au premier appel)."""
    meta.create_all(engine)
    with engine.connect() as conn:
        conn.execute(select(1))
    return {"status": "ready"}


@app.get("/", response_class=HTMLResponse)
def index(request: Request, q: str = ""):
    return templates.TemplateResponse(request, "index.html", {"q": q, "tasks": find_tasks(q)})


@app.get("/api/tasks")
def list_tasks(q: str = ""):
    return find_tasks(q)


@app.post("/api/tasks", status_code=201)
def create_task(task: TaskIn):
    with engine.begin() as conn:
        result = conn.execute(insert(tasks).values(title=task.title))
        return {"id": result.inserted_primary_key[0], "title": task.title}

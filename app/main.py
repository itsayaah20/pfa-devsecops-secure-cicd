import csv
import io
import os
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select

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


# PostgreSQL refuse l'octet nul dans un texte : on le rejette à l'entrée (422) au lieu d'échouer en 500
NO_NUL = r"^[^\x00]*$"
Search = Annotated[str, Query(pattern=NO_NUL)]


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=120, pattern=NO_NUL)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


def find_tasks(q: str = "", limit: int = 100) -> list[dict]:
    query = select(tasks).where(tasks.c.title.contains(q, autoescape=True)).limit(limit)
    with engine.connect() as conn:
        return [dict(row) for row in conn.execute(query).mappings()]


def csv_safe(value: str) -> str:
    """Empêche qu'un tableur exécute un titre comme une formule (injection CSV)."""
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else value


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
def index(request: Request, q: Search = ""):
    return templates.TemplateResponse(request, "index.html", {"q": q, "tasks": find_tasks(q)})


@app.get("/api/tasks")
def list_tasks(q: Search = ""):
    return find_tasks(q)


@app.get("/tasks.csv")
def export_tasks(q: Search = ""):
    """Export CSV (séparateur « ; » et BOM UTF-8 pour Excel), avec le même filtre que la recherche."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow(["id", "titre"])
    writer.writerows([t["id"], csv_safe(t["title"])] for t in find_tasks(q, limit=10_000))
    return Response(
        "\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="taches.csv"'},
    )


@app.post("/api/tasks", status_code=201)
def create_task(task: TaskIn):
    with engine.begin() as conn:
        result = conn.execute(insert(tasks).values(title=task.title))
        return {"id": result.inserted_primary_key[0], "title": task.title}

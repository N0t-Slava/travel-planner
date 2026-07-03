from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import init_db
from app.external import ArtInstituteClient
from app.routers import artworks, projects


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    app.state.art_client = ArtInstituteClient()
    try:
        yield
    finally:
        app.state.art_client.close()


app = FastAPI(
    title="Travel Planner API",
    description="CRUD API for travel projects, Art Institute places, notes, and visited state.",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(projects.router, prefix="/api/v1")
app.include_router(artworks.router, prefix="/api/v1")


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}

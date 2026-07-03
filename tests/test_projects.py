from __future__ import annotations

from collections.abc import AsyncGenerator, Generator

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.dependencies import get_art_client
from app.external import ExternalPlace, ExternalPlaceNotFound
from app.main import app

pytestmark = pytest.mark.anyio


engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class FakeArtClient:
    def get_artwork(self, external_id: str) -> ExternalPlace:
        external_id = str(external_id)
        if external_id == "404":
            raise ExternalPlaceNotFound("not found")
        return ExternalPlace(
            external_id=external_id,
            title=f"Artwork {external_id}",
            artist_title="Test Artist",
            image_id=f"image-{external_id}",
            image_url=f"https://images.example/{external_id}.jpg",
            api_url=f"https://api.artic.edu/api/v1/artworks/{external_id}",
        )

    def search_artworks(self, q: str | None, page: int, limit: int) -> tuple[list[ExternalPlace], int]:
        return (
            [
                ExternalPlace(
                    external_id="1",
                    title="Artwork 1",
                    artist_title="Test Artist",
                    image_id="image-1",
                    image_url="https://images.example/1.jpg",
                    api_url="https://api.artic.edu/api/v1/artworks/1",
                )
            ],
            1,
        )


async def override_get_db() -> AsyncGenerator[Session, None]:
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


async def override_get_art_client() -> FakeArtClient:
    return FakeArtClient()


@pytest.fixture(autouse=True)
def reset_database() -> Generator[None, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture()
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture()
async def client() -> AsyncGenerator[httpx.AsyncClient, None]:
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_art_client] = override_get_art_client
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client
    app.dependency_overrides.clear()


async def create_project(client: httpx.AsyncClient, external_ids: list[str] | None = None) -> dict:
    external_ids = external_ids or ["1"]
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "Chicago art weekend",
            "description": "A short museum-focused trip",
            "start_date": "2026-09-12",
            "places": [{"external_id": external_id, "notes": "See first"} for external_id in external_ids],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_and_read_project_with_places(client: httpx.AsyncClient) -> None:
    project = await create_project(client, ["129884"])

    assert project["name"] == "Chicago art weekend"
    assert project["status"] == "active"
    assert len(project["places"]) == 1
    assert project["places"][0]["external_id"] == "129884"

    listed = (await client.get("/api/v1/projects")).json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == project["id"]

    places = (await client.get(f"/api/v1/projects/{project['id']}/places")).json()
    assert places["total"] == 1
    assert places["items"][0]["external_title"] == "Artwork 129884"


async def test_rejects_duplicate_place_in_same_project(client: httpx.AsyncClient) -> None:
    project = await create_project(client, ["1"])

    duplicate = await client.post(
        f"/api/v1/projects/{project['id']}/places",
        json={"external_id": "1"},
    )
    assert duplicate.status_code == 409

    duplicated_create = await client.post(
        "/api/v1/projects",
        json={
            "name": "Duplicate project",
            "places": [{"external_id": "2"}, {"external_id": "2"}],
        },
    )
    assert duplicated_create.status_code == 422


async def test_enforces_project_place_limit(client: httpx.AsyncClient) -> None:
    project = await create_project(client, [str(value) for value in range(1, 11)])

    response = await client.post(
        f"/api/v1/projects/{project['id']}/places",
        json={"external_id": "11"},
    )
    assert response.status_code == 409
    assert "more than 10 places" in response.json()["detail"]


async def test_completed_project_and_delete_rule(client: httpx.AsyncClient) -> None:
    project = await create_project(client, ["1", "2"])
    places = project["places"]

    first = await client.patch(
        f"/api/v1/projects/{project['id']}/places/{places[0]['id']}",
        json={"visited": True},
    )
    assert first.status_code == 200
    assert (await client.get(f"/api/v1/projects/{project['id']}")).json()["status"] == "active"

    second = await client.patch(
        f"/api/v1/projects/{project['id']}/places/{places[1]['id']}",
        json={"visited": True},
    )
    assert second.status_code == 200
    assert (await client.get(f"/api/v1/projects/{project['id']}")).json()["status"] == "completed"

    delete_response = await client.delete(f"/api/v1/projects/{project['id']}")
    assert delete_response.status_code == 409


async def test_rejects_unknown_external_place(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/projects",
        json={"name": "Invalid external place", "places": [{"external_id": "404"}]},
    )
    assert response.status_code == 404
    assert "Art Institute API" in response.json()["detail"]


async def test_search_artworks_proxy(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/artworks/search?q=monet")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["external_id"] == "1"

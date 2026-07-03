# Travel Planner API

FastAPI CRUD service for managing travel projects, external Art Institute of Chicago artworks as places to visit, notes, and visited/completed state.

## Features

- Create, list, read, update, and delete travel projects.
- Create a project with up to 10 external places in the same request.
- Add validated Art Institute artworks to an existing project.
- Prevent duplicate external places within the same project.
- Update project-place notes and mark places as visited.
- Automatically mark a project as `completed` when all of its places are visited.
- Prevent deleting a project when any place has already been visited.
- Pagination/filtering for project and place lists.
- In-memory TTL cache for Art Institute detail lookups.
- Optional HTTP Basic auth via environment variables.
- OpenAPI docs at `/docs` and a Postman collection in `postman/`.

## Tech Stack

- Python 3.12
- FastAPI
- SQLAlchemy
- SQLite
- httpx
- pytest

## Run Locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API will be available at:

- `http://127.0.0.1:8000`
- Swagger/OpenAPI: `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/health`

## Run With Docker

```bash
docker compose up --build
```

The Compose setup stores SQLite data in a named volume and exposes the API on `http://127.0.0.1:8000`.

## Environment Variables

| Name | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./travel_planner.db` | SQLAlchemy database URL. |
| `ARTIC_API_BASE_URL` | `https://api.artic.edu/api/v1` | Art Institute API base URL. |
| `ARTIC_CACHE_TTL_SECONDS` | `3600` | TTL for cached external artwork detail responses. |
| `ARTIC_TIMEOUT_SECONDS` | `10` | Timeout for Art Institute API requests. |
| `AIC_USER_AGENT` | `travel-planner-api (local)` | Sent as the `AIC-User-Agent` header. |
| `TRAVEL_PLANNER_BASIC_AUTH_USERNAME` | unset | Enables Basic auth when set with password. |
| `TRAVEL_PLANNER_BASIC_AUTH_PASSWORD` | unset | Enables Basic auth when set with username. |

## API Summary

Project endpoints:

- `POST /api/v1/projects`
- `GET /api/v1/projects?page=1&size=20&status=active&search=chicago`
- `GET /api/v1/projects/{project_id}`
- `PATCH /api/v1/projects/{project_id}`
- `DELETE /api/v1/projects/{project_id}`

Project place endpoints:

- `POST /api/v1/projects/{project_id}/places`
- `GET /api/v1/projects/{project_id}/places?page=1&size=20&visited=false`
- `GET /api/v1/projects/{project_id}/places/{place_id}`
- `PATCH /api/v1/projects/{project_id}/places/{place_id}`

External lookup helper:

- `GET /api/v1/artworks/search?q=monet&page=1&limit=10`

## Example Requests

Create a project with places:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/projects \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Chicago art weekend",
    "description": "A short museum-focused trip",
    "start_date": "2026-09-12",
    "places": [
      {
        "external_id": "129884",
        "notes": "Start here"
      }
    ]
  }'
```

Add another place:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/projects/1/places \
  -H "Content-Type: application/json" \
  -d '{"external_id": "27992", "notes": "See in the afternoon"}'
```

Mark a place as visited:

```bash
curl -X PATCH http://127.0.0.1:8000/api/v1/projects/1/places/1 \
  -H "Content-Type: application/json" \
  -d '{"visited": true}'
```

## Postman / OpenAPI

- Postman collection: `postman/travel-planner.postman_collection.json`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
- Swagger UI: `http://127.0.0.1:8000/docs`

## Tests

```bash
pytest
```

The tests use an in-memory SQLite database and a fake Art Institute client, so they run without network access.

## Art Institute API

This service validates external places through the Art Institute of Chicago API. The implementation uses artwork search/detail endpoints, field selection, and the recommended `AIC-User-Agent` header.

Docs: https://api.artic.edu/docs/


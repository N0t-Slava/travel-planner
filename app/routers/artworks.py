from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dependencies import get_art_client
from app.external import ArtInstituteClient, ExternalServiceError
from app.schemas import ExternalPlaceRead, ExternalPlaceSearchResponse, Pagination
from app.security import require_basic_auth

router = APIRouter(
    prefix="/artworks",
    tags=["artworks"],
    dependencies=[Depends(require_basic_auth)],
)


@router.get("/search", response_model=ExternalPlaceSearchResponse)
async def search_artworks(
    q: str | None = Query(default=None, min_length=1, max_length=120),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=50),
    art_client: ArtInstituteClient = Depends(get_art_client),
) -> ExternalPlaceSearchResponse:
    try:
        places, total = art_client.search_artworks(q=q, page=page, limit=limit)
    except ExternalServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    pagination = Pagination.from_total(total=total, page=page, size=limit)
    return ExternalPlaceSearchResponse(
        items=[ExternalPlaceRead(**place.__dict__) for place in places],
        **pagination.model_dump(),
    )

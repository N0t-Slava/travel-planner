from __future__ import annotations

from fastapi import Request

from app.external import ArtInstituteClient


async def get_art_client(request: Request) -> ArtInstituteClient:
    return request.app.state.art_client

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import get_settings

ARTWORK_FIELDS = "id,title,artist_title,image_id,thumbnail"


class ExternalPlaceNotFound(Exception):
    pass


class ExternalServiceError(Exception):
    pass


@dataclass(frozen=True)
class ExternalPlace:
    external_id: str
    title: str
    artist_title: str | None
    image_id: str | None
    image_url: str | None
    api_url: str


class ArtInstituteClient:
    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        cache_ttl_seconds: int | None = None,
        user_agent: str | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.artic_api_base_url).rstrip("/")
        self.cache_ttl_seconds = settings.artic_cache_ttl_seconds if cache_ttl_seconds is None else cache_ttl_seconds
        timeout = settings.artic_timeout_seconds if timeout_seconds is None else timeout_seconds
        headers = {"AIC-User-Agent": user_agent or settings.artic_user_agent}
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout, headers=headers)
        self._cache: dict[str, tuple[float, ExternalPlace]] = {}

    def close(self) -> None:
        self._client.close()

    def get_artwork(self, external_id: str) -> ExternalPlace:
        external_id = str(external_id).strip()
        cached = self._cache.get(external_id)
        if cached and time.monotonic() - cached[0] <= self.cache_ttl_seconds:
            return cached[1]

        try:
            response = self._client.get(f"/artworks/{external_id}", params={"fields": ARTWORK_FIELDS})
        except httpx.HTTPError as exc:
            raise ExternalServiceError("Art Institute API is unavailable") from exc

        if response.status_code == 404:
            raise ExternalPlaceNotFound(f"Artwork {external_id} was not found")
        if response.status_code >= 400:
            raise ExternalServiceError("Art Institute API returned an error")

        payload = response.json()
        data = payload.get("data")
        if not isinstance(data, dict) or data.get("id") is None:
            raise ExternalPlaceNotFound(f"Artwork {external_id} was not found")

        place = self._build_place(data, payload.get("config"))
        self._cache[external_id] = (time.monotonic(), place)
        return place

    def search_artworks(self, q: str | None, page: int, limit: int) -> tuple[list[ExternalPlace], int]:
        path = "/artworks/search" if q else "/artworks"
        params: dict[str, Any] = {"page": page, "limit": limit, "fields": ARTWORK_FIELDS}
        if q:
            params["q"] = q

        try:
            response = self._client.get(path, params=params)
        except httpx.HTTPError as exc:
            raise ExternalServiceError("Art Institute API is unavailable") from exc

        if response.status_code >= 400:
            raise ExternalServiceError("Art Institute API returned an error")

        payload = response.json()
        data = payload.get("data", [])
        config = payload.get("config")
        pagination = payload.get("pagination", {})
        total = int(pagination.get("total") or len(data))
        return [self._build_place(item, config) for item in data], total

    def _build_place(self, data: dict[str, Any], config: dict[str, Any] | None) -> ExternalPlace:
        external_id = str(data["id"])
        title = data.get("title") or f"Artwork {external_id}"
        image_id = data.get("image_id")
        iiif_url = (config or {}).get("iiif_url")
        image_url = f"{iiif_url}/{image_id}/full/843,/0/default.jpg" if iiif_url and image_id else None
        return ExternalPlace(
            external_id=external_id,
            title=title,
            artist_title=data.get("artist_title"),
            image_id=image_id,
            image_url=image_url,
            api_url=f"{self.base_url}/artworks/{external_id}",
        )


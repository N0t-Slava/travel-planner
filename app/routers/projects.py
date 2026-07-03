from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import get_art_client
from app.enums import ProjectStatus
from app.external import ArtInstituteClient, ExternalPlace, ExternalPlaceNotFound, ExternalServiceError
from app.models import Project, ProjectPlace, utcnow
from app.schemas import (
    Pagination,
    ProjectCreate,
    ProjectListResponse,
    ProjectPlaceCreate,
    ProjectPlaceListResponse,
    ProjectPlaceRead,
    ProjectPlaceUpdate,
    ProjectRead,
    ProjectUpdate,
)
from app.security import require_basic_auth

MAX_PLACES_PER_PROJECT = 10

router = APIRouter(
    prefix="/projects",
    tags=["projects"],
    dependencies=[Depends(require_basic_auth)],
)


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    art_client: ArtInstituteClient = Depends(get_art_client),
) -> Project:
    external_places = [_validate_external_place(art_client, place.external_id) for place in payload.places]
    normalized_external_ids = [place.external_id for place in external_places]
    if len(normalized_external_ids) != len(set(normalized_external_ids)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The same external place cannot be added to a project more than once",
        )

    project = Project(
        name=payload.name,
        description=payload.description,
        start_date=payload.start_date,
    )
    db.add(project)
    db.flush()

    for place_payload, external_place in zip(payload.places, external_places, strict=True):
        project.places.append(_make_project_place(project.id, place_payload, external_place))

    try:
        _refresh_project_status(db, project)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The same external place cannot be added to a project more than once",
        ) from exc
    return _get_project_or_404(db, project.id, load_places=True)


@router.get("", response_model=ProjectListResponse)
async def list_projects(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    status_filter: ProjectStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    db: Session = Depends(get_db),
) -> ProjectListResponse:
    conditions = []
    if status_filter is not None:
        conditions.append(Project.status == status_filter)
    if search:
        conditions.append(Project.name.ilike(f"%{search}%"))

    total = db.scalar(select(func.count(Project.id)).where(*conditions)) or 0
    projects = (
        db.execute(
            select(Project)
            .options(selectinload(Project.places))
            .where(*conditions)
            .order_by(Project.created_at.desc(), Project.id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        .scalars()
        .all()
    )
    pagination = Pagination.from_total(total=total, page=page, size=size)
    return ProjectListResponse(items=projects, **pagination.model_dump())


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: int, db: Session = Depends(get_db)) -> Project:
    return _get_project_or_404(db, project_id, load_places=True)


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: int,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
) -> Project:
    project = _get_project_or_404(db, project_id, load_places=True)
    if "name" in payload.model_fields_set:
        project.name = payload.name or project.name
    if "description" in payload.model_fields_set:
        project.description = payload.description
    if "start_date" in payload.model_fields_set:
        project.start_date = payload.start_date

    project.updated_at = utcnow()
    db.commit()
    return _get_project_or_404(db, project_id, load_places=True)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: int, db: Session = Depends(get_db)) -> Response:
    project = _get_project_or_404(db, project_id, load_places=False)
    visited_count = db.scalar(
        select(func.count(ProjectPlace.id)).where(
            ProjectPlace.project_id == project_id,
            ProjectPlace.visited.is_(True),
        )
    )
    if visited_count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project cannot be deleted because at least one place is already visited",
        )

    db.delete(project)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{project_id}/places", response_model=ProjectPlaceRead, status_code=status.HTTP_201_CREATED)
async def add_place_to_project(
    project_id: int,
    payload: ProjectPlaceCreate,
    db: Session = Depends(get_db),
    art_client: ArtInstituteClient = Depends(get_art_client),
) -> ProjectPlace:
    project = _get_project_or_404(db, project_id, load_places=True)
    _ensure_project_can_accept_place(db, project_id, payload.external_id)

    external_place = _validate_external_place(art_client, payload.external_id)
    project_place = _make_project_place(project.id, payload, external_place)
    project.places.append(project_place)
    _refresh_project_status(db, project)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This external place already exists in the project",
        ) from exc

    return _get_project_place_or_404(db, project_id, project_place.id)


@router.get("/{project_id}/places", response_model=ProjectPlaceListResponse)
async def list_project_places(
    project_id: int,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    visited: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ProjectPlaceListResponse:
    _get_project_or_404(db, project_id, load_places=False)

    conditions = [ProjectPlace.project_id == project_id]
    if visited is not None:
        conditions.append(ProjectPlace.visited.is_(visited))

    total = db.scalar(select(func.count(ProjectPlace.id)).where(*conditions)) or 0
    places = (
        db.execute(
            select(ProjectPlace)
            .where(*conditions)
            .order_by(ProjectPlace.id.asc())
            .offset((page - 1) * size)
            .limit(size)
        )
        .scalars()
        .all()
    )
    pagination = Pagination.from_total(total=total, page=page, size=size)
    return ProjectPlaceListResponse(items=places, **pagination.model_dump())


@router.get("/{project_id}/places/{place_id}", response_model=ProjectPlaceRead)
async def get_project_place(project_id: int, place_id: int, db: Session = Depends(get_db)) -> ProjectPlace:
    _get_project_or_404(db, project_id, load_places=False)
    return _get_project_place_or_404(db, project_id, place_id)


@router.patch("/{project_id}/places/{place_id}", response_model=ProjectPlaceRead)
async def update_project_place(
    project_id: int,
    place_id: int,
    payload: ProjectPlaceUpdate,
    db: Session = Depends(get_db),
) -> ProjectPlace:
    project = _get_project_or_404(db, project_id, load_places=True)
    place = _get_project_place_or_404(db, project_id, place_id)

    if "notes" in payload.model_fields_set:
        place.notes = payload.notes
    if "visited" in payload.model_fields_set:
        place.visited = bool(payload.visited)
        place.visited_at = utcnow() if payload.visited else None

    place.updated_at = utcnow()
    _refresh_project_status(db, project)
    db.commit()
    return _get_project_place_or_404(db, project_id, place_id)


def _get_project_or_404(db: Session, project_id: int, *, load_places: bool) -> Project:
    statement = select(Project).where(Project.id == project_id)
    if load_places:
        statement = statement.options(selectinload(Project.places))
    project = db.execute(statement).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


def _get_project_place_or_404(db: Session, project_id: int, place_id: int) -> ProjectPlace:
    place = db.execute(
        select(ProjectPlace).where(ProjectPlace.project_id == project_id, ProjectPlace.id == place_id)
    ).scalar_one_or_none()
    if place is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project place not found")
    return place


def _ensure_project_can_accept_place(db: Session, project_id: int, external_id: str) -> None:
    place_count = db.scalar(select(func.count(ProjectPlace.id)).where(ProjectPlace.project_id == project_id)) or 0
    if place_count >= MAX_PLACES_PER_PROJECT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A project cannot contain more than {MAX_PLACES_PER_PROJECT} places",
        )

    duplicate = db.scalar(
        select(ProjectPlace.id).where(
            ProjectPlace.project_id == project_id,
            ProjectPlace.external_id == external_id,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This external place already exists in the project",
        )


def _validate_external_place(art_client: ArtInstituteClient, external_id: str) -> ExternalPlace:
    try:
        return art_client.get_artwork(external_id)
    except ExternalPlaceNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"External place {external_id} was not found in the Art Institute API",
        ) from exc
    except ExternalServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


def _make_project_place(project_id: int, payload: ProjectPlaceCreate, external_place: ExternalPlace) -> ProjectPlace:
    return ProjectPlace(
        project_id=project_id,
        external_id=external_place.external_id,
        external_title=external_place.title,
        external_artist_title=external_place.artist_title,
        external_image_id=external_place.image_id,
        external_image_url=external_place.image_url,
        external_api_url=external_place.api_url,
        notes=payload.notes,
    )


def _refresh_project_status(db: Session, project: Project) -> None:
    db.flush()
    places = db.execute(select(ProjectPlace).where(ProjectPlace.project_id == project.id)).scalars().all()
    project.status = ProjectStatus.completed if places and all(place.visited for place in places) else ProjectStatus.active
    project.updated_at = utcnow()

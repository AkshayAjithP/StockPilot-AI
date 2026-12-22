import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    require_master_data_admin,
    require_master_data_admin_with_csrf,
    resolve_create_company_id,
)
from app.db.session import get_db
from app.services.auth_service import AuthenticatedSession
from app.services.csv_import_service import (
    SUPPORTED_ENTITIES,
    commit_csv_import,
    get_csv_template,
    preview_csv_import,
)

router = APIRouter(prefix="/imports", tags=["CSV Bulk Import"])


class CsvImportBody(BaseModel):
    csv_content: str = Field(..., min_length=1, max_length=2_000_000)
    company_id: uuid.UUID | None = None


def _validate_entity(entity: str) -> str:
    ent = entity.strip().lower()
    if ent not in SUPPORTED_ENTITIES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unsupported import entity '{entity}'.",
        )
    return ent


@router.get("/{entity}/template")
def download_import_template(
    entity: str,
    _auth: AuthenticatedSession = Depends(require_master_data_admin),
):
    ent = _validate_entity(entity)
    filename, content = get_csv_template(ent)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{entity}/preview")
def preview_import(
    entity: str,
    payload: CsvImportBody,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    ent = _validate_entity(entity)
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    try:
        return preview_csv_import(
            db, entity=ent, company_id=company_id, csv_text=payload.csv_content
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{entity}/commit")
def commit_import(
    entity: str,
    payload: CsvImportBody,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    ent = _validate_entity(entity)
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    try:
        return commit_csv_import(
            db,
            entity=ent,
            company_id=company_id,
            csv_text=payload.csv_content,
            actor=auth.user,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

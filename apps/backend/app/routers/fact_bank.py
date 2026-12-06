"""Fact bank endpoints: read, replace, and fold resumes into the bank."""

import logging
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.ai_budget import AIOperationDeadlineExceeded, AIOperationRoute
from app.ai_limits import PromptSizeError, require_source_size
from app.database import DatabaseBusyError, db
from app.routers.resumes import _get_original_resume_data, convert_upload_to_markdown
from app.schemas.fact_bank import (
    FactBank,
    FactBankImportResponse,
    FactBankMergeRequest,
    FactBankMergeSummary,
    FactBankResponse,
    FactBankUpdateRequest,
)
from app.services.fact_bank import merge_resume_into_bank, normalize_bank
from app.services.parser import parse_resume_to_json

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/fact-bank", tags=["Fact Bank"])
# File import parses with the LLM, so it gets the AI operation deadline.
ai_router = APIRouter(
    route_class=AIOperationRoute, prefix="/fact-bank", tags=["Fact Bank"]
)


def _response(stored: dict[str, Any]) -> FactBankResponse:
    return FactBankResponse(
        fact_bank=FactBank.model_validate(normalize_bank(stored["data"])),
        enabled=stored["enabled"],
        updated_at=stored["updated_at"],
    )


async def _merge(resume_data: dict[str, Any], source: str) -> FactBankImportResponse:
    stored = await db.get_fact_bank()
    merged, summary = merge_resume_into_bank(stored["data"], resume_data, source)
    saved = await db.save_fact_bank(merged, stored["enabled"])
    return FactBankImportResponse(**_response(saved).model_dump(), summary=summary)


@router.get("", response_model=FactBankResponse)
async def get_fact_bank() -> FactBankResponse:
    """The fact bank (empty when nothing has been saved)."""
    return _response(await db.get_fact_bank())


@router.put("", response_model=FactBankResponse)
async def update_fact_bank(request: FactBankUpdateRequest) -> FactBankResponse:
    """Replace the whole fact bank and its tailoring default."""
    normalized = normalize_bank(request.fact_bank.model_dump())
    return _response(await db.save_fact_bank(normalized, request.enabled))


@router.post("/merge", response_model=FactBankImportResponse)
async def merge_into_fact_bank(request: FactBankMergeRequest) -> FactBankImportResponse:
    """Fold structured resume data into the bank (adds, never removes)."""
    return await _merge(request.resume_data.model_dump(), request.source)


@router.post("/import-resume/{resume_id}", response_model=FactBankImportResponse)
async def import_resume_into_fact_bank(resume_id: str) -> FactBankImportResponse:
    """Fold a resume already in the app (a master or a tailored one) into the bank."""
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    data = _get_original_resume_data(resume)
    if not data:
        raise HTTPException(
            status_code=422,
            detail="This resume has no structured data yet. Open it in the builder first.",
        )
    source = resume.get("title") or resume.get("filename") or "Resume"
    return await _merge(data, source)


@ai_router.post("/import-file", response_model=FactBankImportResponse)
async def import_file_into_fact_bank(
    file: UploadFile = File(...),
) -> FactBankImportResponse:
    """Parse an uploaded PDF/DOCX resume with the AI and fold it into the bank."""
    markdown = await convert_upload_to_markdown(file)
    require_source_size(markdown)
    try:
        parsed = await parse_resume_to_json(markdown)
    except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.error("Fact bank import: parsing %s failed: %s", file.filename, e)
        raise HTTPException(
            status_code=502,
            detail="Could not read this resume with the AI. Check the AI provider in Settings and try again.",
        ) from e
    return await _merge(parsed, file.filename or "Uploaded resume")


__all__ = ["router", "ai_router", "FactBankMergeSummary"]

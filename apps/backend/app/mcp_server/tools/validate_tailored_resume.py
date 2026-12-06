from typing import Any

from app.mcp_server.tools._shared import (
    ensure_within_size_limit,
    require_job,
    require_resume,
    tailoring_report,
    tailoring_source,
)
from app.schemas import ResumeData


async def validate_tailored_resume(
    source_resume_id: str,
    resume_data: ResumeData,
    job_id: str | None = None,
    use_fact_bank: bool = False,
) -> dict[str, Any]:
    """Dry-run the preservation checks save_tailored_resume enforces. Writes nothing.

    Set use_fact_bank (with job_id) when you tailored from get_fact_bank_source.
    """
    source = await require_resume(source_resume_id)
    job = await require_job(job_id) if job_id else None
    candidate = resume_data.model_dump()
    ensure_within_size_limit(candidate)
    original = await tailoring_source(source, job, use_fact_bank)
    return tailoring_report(original, candidate)

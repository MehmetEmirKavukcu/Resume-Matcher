from typing import Any

from app.database import db
from app.mcp_server.tools._shared import (
    _cached_job_keywords,
    guard,
    require_job,
    require_resume,
    require_structured,
)
from app.services.fact_bank import build_fact_bank_source


@guard
async def get_fact_bank_source(source_resume_id: str, job_id: str) -> dict[str, Any]:
    """The master resume widened with fact bank facts for this job: tailor from this.

    For each master role the bank also has, the title becomes the version title that best
    fits the job, and the most relevant of the master's and the bank's bullets are kept, as
    many as the master had. Bank skills the job asks for are added. Set the job's keywords
    (set_job_keywords) first. Then tailor resume_data under the usual rules and save it with
    use_fact_bank true. fact_bank_usage is null when the bank adds nothing for this job.
    """
    source = await require_resume(source_resume_id)
    job = await require_job(job_id)
    stored = await db.get_fact_bank()
    keywords = _cached_job_keywords(job)
    widened, usage = build_fact_bank_source(
        require_structured(source), stored["data"], job["content"], keywords or {}
    )
    result: dict[str, Any] = {
        "resume_data": widened,
        "fact_bank_usage": usage.model_dump() if usage else None,
    }
    if not keywords:
        result["warning"] = (
            "This job has no keywords yet, so titles and bullets were chosen without "
            "them. Call set_job_keywords, then call this again."
        )
    return result

from typing import Any

from pydantic import Field

from app.database import db
from app.mcp_server.tools._shared import guard
from app.schemas import ResumeData
from app.services.fact_bank import merge_resume_into_bank


@guard
async def add_to_fact_bank(
    resume_data: ResumeData,
    source: str = Field("", max_length=200),
) -> dict[str, Any]:
    """Fold a resume's facts into the fact bank. Adds, never changes or removes.

    Pass another version of the user's resume as resume_data, copied faithfully (as for
    create_master_resume), and source as a short label such as its file name. Each role joins
    the bank role at the same employer as a new version, unless one with the same title exists.
    """
    stored = await db.get_fact_bank()
    merged, summary = merge_resume_into_bank(
        stored["data"], resume_data.model_dump(), source
    )
    await db.save_fact_bank(merged, stored["enabled"])
    return {"summary": summary.model_dump(), "fact_bank": merged}

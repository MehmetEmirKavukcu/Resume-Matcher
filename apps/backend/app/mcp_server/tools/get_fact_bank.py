from typing import Any

from app.database import db
from app.mcp_server.tools._shared import guard
from app.schemas.fact_bank import FactBank
from app.services.fact_bank import normalize_bank


@guard
async def get_fact_bank() -> dict[str, Any]:
    """Get the fact bank: every role version, bullet, project and skill the user can claim.

    Roles are grouped by employer; each has versions (a title plus bullets, usually one per
    resume it came from). enabled is the app's default for using it when tailoring.
    """
    stored = await db.get_fact_bank()
    return {
        "fact_bank": FactBank.model_validate(
            normalize_bank(stored["data"])
        ).model_dump(),
        "enabled": stored["enabled"],
        "updated_at": stored["updated_at"],
    }

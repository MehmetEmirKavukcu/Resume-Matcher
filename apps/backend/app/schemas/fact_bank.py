"""Fact bank schemas.

The fact bank holds everything the user can truthfully claim, beyond what one
master resume shows. Modeled on Resume-Tailor-AI's fact bank: each role is
grouped by company and can carry several *versions* (a title plus bullets,
usually one per resume it came from), so the same job can be presented from
different angles. Tailoring picks from it; see ``app/services/fact_bank.py``.
"""

from typing import Annotated

from pydantic import BaseModel, Field

from app.schemas.models import FactBankTitleChange as FactBankTitleChange
from app.schemas.models import FactBankUsage as FactBankUsage
from app.schemas.models import ResumeData

MAX_BANK_EXPERIENCES = 60
MAX_VERSIONS_PER_EXPERIENCE = 12
MAX_BULLETS_PER_LIST = 40
MAX_BANK_PROJECTS = 40
MAX_BANK_SKILLS = 300
MAX_BULLET_CHARS = 1000
MAX_LABEL_CHARS = 200

BulletText = Annotated[str, Field(max_length=MAX_BULLET_CHARS)]
SkillText = Annotated[str, Field(max_length=MAX_LABEL_CHARS)]


class FactVersion(BaseModel):
    """One way of presenting a role: a title and the bullets that go with it."""

    id: str = Field("", max_length=64)
    title: str = Field("", max_length=MAX_LABEL_CHARS)
    bullets: list[BulletText] = Field(
        default_factory=list, max_length=MAX_BULLETS_PER_LIST
    )
    # Where this version came from (a resume title, a file name, "Manual").
    source: str = Field("", max_length=MAX_LABEL_CHARS)


class FactExperience(BaseModel):
    """A role at one employer, with every version of it the user has."""

    id: str = Field("", max_length=64)
    company: str = Field("", max_length=MAX_LABEL_CHARS)
    location: str = Field("", max_length=MAX_LABEL_CHARS)
    years: str = Field("", max_length=MAX_LABEL_CHARS)
    versions: list[FactVersion] = Field(
        default_factory=list, max_length=MAX_VERSIONS_PER_EXPERIENCE
    )


class FactProject(BaseModel):
    """A project and every bullet the user can claim for it."""

    id: str = Field("", max_length=64)
    name: str = Field("", max_length=MAX_LABEL_CHARS)
    role: str = Field("", max_length=MAX_LABEL_CHARS)
    years: str = Field("", max_length=MAX_LABEL_CHARS)
    bullets: list[BulletText] = Field(
        default_factory=list, max_length=MAX_BULLETS_PER_LIST
    )


class FactBank(BaseModel):
    experiences: list[FactExperience] = Field(
        default_factory=list, max_length=MAX_BANK_EXPERIENCES
    )
    projects: list[FactProject] = Field(
        default_factory=list, max_length=MAX_BANK_PROJECTS
    )
    skills: list[SkillText] = Field(default_factory=list, max_length=MAX_BANK_SKILLS)


class FactBankResponse(BaseModel):
    fact_bank: FactBank
    # Default for tailoring when a request does not say (the queue, agent tools).
    enabled: bool
    updated_at: str | None = None


class FactBankUpdateRequest(BaseModel):
    fact_bank: FactBank
    enabled: bool = True


class FactBankMergeSummary(BaseModel):
    """What one import added to the bank."""

    experiences_added: int = 0
    versions_added: int = 0
    bullets_added: int = 0
    projects_added: int = 0
    skills_added: int = 0


class FactBankImportResponse(FactBankResponse):
    summary: FactBankMergeSummary


class FactBankMergeRequest(BaseModel):
    """Resume data to fold into the bank (agent mode, or a parsed file)."""

    resume_data: ResumeData
    source: str = Field("", max_length=MAX_LABEL_CHARS)

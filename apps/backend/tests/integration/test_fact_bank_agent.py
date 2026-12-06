"""Fact bank in agent mode: add to it, tailor from the widened source, save."""

import copy
from typing import Any

import pytest

from tests.integration.test_mcp_server import call, call_error, connect

pytestmark = pytest.mark.integration

MASTER: dict[str, Any] = {
    "personalInfo": {"name": "Ada Lovelace", "email": "ada@example.com"},
    "summary": "Analyst who ships.",
    "workExperience": [
        {
            "id": 1,
            "title": "Data Analyst",
            "company": "Acme Inc.",
            "years": "Jan 2021 - Dec 2023",
            "description": ["Built dashboards in SQL", "Cleaned survey data"],
        }
    ],
    "additional": {"technicalSkills": ["Python"]},
}
OTHER_CV: dict[str, Any] = {
    "workExperience": [
        {
            "title": "Product Manager",
            "company": "ACME",
            "years": "Jan 2021 - Dec 2023",
            "description": [
                "Owned the roadmap with five stakeholders",
                "Ran A/B tests on onboarding",
            ],
        }
    ],
    "additional": {"technicalSkills": ["Figma", "Kubernetes"]},
}
JOB = "Product Manager at Example. Own the roadmap with stakeholders. Figma a plus."
KEYWORDS = {
    "company": "Example",
    "role": "Product Manager",
    "keywords": ["roadmap", "stakeholders"],
    "preferred_skills": ["Figma"],
}


async def _setup(mcp: Any) -> tuple[str, str]:
    created = await call(mcp, "create_master_resume", {"resume_data": MASTER})
    added = await call(
        mcp, "add_to_fact_bank", {"resume_data": OTHER_CV, "source": "pm.pdf"}
    )
    assert added["summary"]["versions_added"] == 1
    assert added["summary"]["experiences_added"] == 1
    job = await call(mcp, "add_job", {"job_description": JOB, "keywords": KEYWORDS})
    return created["resume_id"], job["job_id"]


async def test_get_fact_bank_shows_what_was_added() -> None:
    async with connect() as mcp:
        await _setup(mcp)
        bank = await call(mcp, "get_fact_bank")
        assert bank["enabled"] is True
        version = bank["fact_bank"]["experiences"][0]["versions"][0]
        assert version["title"] == "Product Manager"
        assert version["source"] == "pm.pdf"
        assert bank["fact_bank"]["skills"] == ["Figma", "Kubernetes"]


async def test_tailor_from_the_widened_source_and_save_with_the_bank() -> None:
    async with connect() as mcp:
        master_id, job_id = await _setup(mcp)
        built = await call(
            mcp,
            "get_fact_bank_source",
            {"source_resume_id": master_id, "job_id": job_id},
        )
        source = built["resume_data"]
        role = source["workExperience"][0]
        assert role["title"] == "Product Manager"
        assert len(role["description"]) == 2
        assert "Owned the roadmap with five stakeholders" in role["description"]
        assert "Figma" in source["additional"]["technicalSkills"]
        assert "Kubernetes" not in source["additional"]["technicalSkills"]
        assert built["fact_bank_usage"]["titles_changed"][0]["to_title"] == (
            "Product Manager"
        )
        assert "warning" not in built

        tailored = copy.deepcopy(source)
        tailored["summary"] = "Product-minded analyst who owns roadmaps."

        # Checked against the master alone, the bank's title and bullet are rejected.
        plain = await call(
            mcp,
            "validate_tailored_resume",
            {"source_resume_id": master_id, "resume_data": tailored},
        )
        assert plain["valid"] is False

        with_bank = await call(
            mcp,
            "validate_tailored_resume",
            {
                "source_resume_id": master_id,
                "resume_data": tailored,
                "job_id": job_id,
                "use_fact_bank": True,
            },
        )
        assert with_bank["valid"] is True, with_bank["violations"]

        saved = await call(
            mcp,
            "save_tailored_resume",
            {
                "source_resume_id": master_id,
                "job_id": job_id,
                "resume_data": tailored,
                "use_fact_bank": True,
            },
        )
        stored = await call(mcp, "get_resume", {"resume_id": saved["resume_id"]})
        assert stored["resume_data"]["workExperience"][0]["title"] == "Product Manager"


async def test_save_without_the_flag_rejects_bank_facts() -> None:
    async with connect() as mcp:
        master_id, job_id = await _setup(mcp)
        built = await call(
            mcp,
            "get_fact_bank_source",
            {"source_resume_id": master_id, "job_id": job_id},
        )
        message = await call_error(
            mcp,
            "save_tailored_resume",
            {
                "source_resume_id": master_id,
                "job_id": job_id,
                "resume_data": built["resume_data"],
            },
        )
        assert "rejected" in message


async def test_fact_bank_validation_needs_the_job() -> None:
    async with connect() as mcp:
        master_id, _job_id = await _setup(mcp)
        message = await call_error(
            mcp,
            "validate_tailored_resume",
            {
                "source_resume_id": master_id,
                "resume_data": MASTER,
                "use_fact_bank": True,
            },
        )
        assert "job_id" in message


async def test_source_without_job_keywords_warns() -> None:
    async with connect() as mcp:
        created = await call(mcp, "create_master_resume", {"resume_data": MASTER})
        await call(mcp, "add_to_fact_bank", {"resume_data": OTHER_CV})
        job = await call(mcp, "add_job", {"job_description": JOB})
        built = await call(
            mcp,
            "get_fact_bank_source",
            {"source_resume_id": created["resume_id"], "job_id": job["job_id"]},
        )
        assert "set_job_keywords" in built["warning"]

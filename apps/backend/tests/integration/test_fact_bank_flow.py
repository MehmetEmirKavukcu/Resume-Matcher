"""Fact bank API, and tailoring with the bank: preview -> confirm.

The bank widens the master for one job (better title, more bullets, wanted
skills). The widened, re-selected source must replace the master for every
source-dependent step, so confirming the exact preview payload passes the
preservation contract, and refinement must treat bank facts as grounded.
"""

import json
from collections.abc import AsyncIterator
from contextlib import ExitStack
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.schemas.models import ImproveDiffResult, ResumeData
from app.services import tailor_selection

MASTER_BULLETS = ["Built dashboards in SQL", "Cleaned survey data"]
BANK_BULLETS = [
    "Owned the roadmap with five stakeholders",
    "Ran A/B tests on onboarding",
]


def _master_data() -> dict[str, Any]:
    return ResumeData.model_validate(
        {
            "personalInfo": {"name": "Ada Lovelace", "email": "ada@example.com"},
            "summary": "Analyst who ships.",
            "workExperience": [
                {
                    "id": 1,
                    "title": "Data Analyst",
                    "company": "Acme Inc.",
                    "years": "Jan 2021 - Dec 2023",
                    "description": MASTER_BULLETS,
                }
            ],
            "additional": {"technicalSkills": ["Python"]},
        }
    ).model_dump()


BANK: dict[str, Any] = {
    "experiences": [
        {
            "company": "Acme",
            "years": "Jan 2021 - Dec 2023",
            "versions": [
                {"title": "Product Manager", "bullets": BANK_BULLETS, "source": "PM cv"}
            ],
        }
    ],
    "projects": [],
    "skills": ["Figma", "Kubernetes"],
}

# Scores over the widened role: master bullets 0-1, bank bullets 2-3.
SCORES = {
    ("workExperience", 0, 0): 80.0,
    ("workExperience", 0, 1): 5.0,
    ("workExperience", 0, 2): 95.0,
    ("workExperience", 0, 3): 10.0,
}


@pytest.fixture
async def master(isolated_db: Any) -> dict[str, Any]:
    data = _master_data()
    return await isolated_db.create_resume_atomic_master(
        content=json.dumps(data),
        content_type="json",
        filename="master.json",
        processed_data=data,
        processing_status="ready",
    )


@pytest.fixture
async def job(isolated_db: Any, master: dict[str, Any]) -> dict[str, Any]:
    return await isolated_db.create_job(
        "Product Manager at Example. Own the roadmap. Figma a plus.",
        master["resume_id"],
    )


@pytest.fixture
async def client(isolated_db: Any) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


@pytest.fixture
def refine() -> AsyncMock:
    return AsyncMock(side_effect=RuntimeError("refinement disabled for test"))


@pytest.fixture(autouse=True)
def pipeline(monkeypatch: pytest.MonkeyPatch, refine: AsyncMock) -> Any:
    """Patch every LLM boundary; the unrefined path keeps improved == source."""
    score_bullets = AsyncMock(return_value=(SCORES, "llm"))
    monkeypatch.setattr(tailor_selection, "score_bullets", score_bullets)
    with ExitStack() as stack:
        for target, kwargs in (
            (
                "extract_job_keywords",
                {
                    "new_callable": AsyncMock,
                    "return_value": {
                        "role": "Product Manager",
                        "keywords": ["roadmap"],
                        "required_skills": [],
                        "preferred_skills": ["Figma"],
                    },
                },
            ),
            (
                "generate_skill_target_plan",
                {
                    "new_callable": AsyncMock,
                    "return_value": {"accepted": [], "rejected": []},
                },
            ),
            (
                "verify_skill_target_plan",
                {"return_value": {"accepted": [], "rejected": []}},
            ),
            (
                "generate_resume_diffs",
                {
                    "new_callable": AsyncMock,
                    "return_value": ImproveDiffResult(changes=[]),
                },
            ),
            (
                "generate_resume_title",
                {"new_callable": AsyncMock, "return_value": "PM - Example"},
            ),
        ):
            stack.enter_context(patch(f"app.routers.resumes.{target}", **kwargs))
        stack.enter_context(patch("app.routers.resumes.refine_resume", refine))
        yield score_bullets


async def _save_bank(client: AsyncClient, enabled: bool = True) -> None:
    res = await client.put(
        "/api/v1/fact-bank", json={"fact_bank": BANK, "enabled": enabled}
    )
    assert res.status_code == 200, res.text


async def _preview(
    client: AsyncClient, master: dict[str, Any], job: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    res = await client.post(
        "/api/v1/resumes/improve/preview",
        json={"resume_id": master["resume_id"], "job_id": job["job_id"], **extra},
    )
    assert res.status_code == 200, res.text
    return res.json()["data"]


# -- API ------------------------------------------------------------------------


async def test_get_returns_an_empty_enabled_bank_by_default(
    client: AsyncClient,
) -> None:
    res = await client.get("/api/v1/fact-bank")
    assert res.status_code == 200
    body = res.json()
    assert body["fact_bank"] == {"experiences": [], "projects": [], "skills": []}
    assert body["enabled"] is True
    assert body["updated_at"] is None


async def test_put_normalizes_and_round_trips(client: AsyncClient) -> None:
    res = await client.put(
        "/api/v1/fact-bank",
        json={
            "fact_bank": {
                "experiences": [
                    {
                        "company": " Acme ",
                        "versions": [{"title": "PM", "bullets": [" a ", ""]}],
                    }
                ],
                "skills": ["SQL", "sql"],
            },
            "enabled": False,
        },
    )
    assert res.status_code == 200, res.text
    got = (await client.get("/api/v1/fact-bank")).json()
    assert got["enabled"] is False
    assert got["updated_at"]
    exp = got["fact_bank"]["experiences"][0]
    assert exp["company"] == "Acme" and exp["id"]
    assert exp["versions"][0]["bullets"] == ["a"]
    assert got["fact_bank"]["skills"] == ["SQL"]


async def test_put_rejects_oversized_text(client: AsyncClient) -> None:
    res = await client.put(
        "/api/v1/fact-bank",
        json={"fact_bank": {"skills": ["x" * 500]}, "enabled": True},
    )
    assert res.status_code == 422


async def test_import_resume_adds_its_roles(
    client: AsyncClient, master: dict[str, Any]
) -> None:
    res = await client.post(f"/api/v1/fact-bank/import-resume/{master['resume_id']}")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["summary"]["experiences_added"] == 1
    assert body["summary"]["bullets_added"] == 2
    version = body["fact_bank"]["experiences"][0]["versions"][0]
    assert version["title"] == "Data Analyst"
    assert version["source"]  # labelled with the resume's title or file name
    # Importing again adds nothing.
    again = await client.post(f"/api/v1/fact-bank/import-resume/{master['resume_id']}")
    assert again.json()["summary"]["bullets_added"] == 0


async def test_import_unknown_resume_is_404(client: AsyncClient) -> None:
    res = await client.post("/api/v1/fact-bank/import-resume/nope")
    assert res.status_code == 404


async def test_merge_keeps_the_enabled_flag(client: AsyncClient) -> None:
    await _save_bank(client, enabled=False)
    res = await client.post(
        "/api/v1/fact-bank/merge",
        json={
            "resume_data": {
                "workExperience": [
                    {"title": "Analyst", "company": "Acme", "description": ["New fact"]}
                ]
            },
            "source": "Old CV",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["enabled"] is False
    assert body["summary"]["versions_added"] == 1
    assert [v["title"] for v in body["fact_bank"]["experiences"][0]["versions"]] == [
        "Product Manager",
        "Analyst",
    ]


async def test_reset_clears_the_bank(client: AsyncClient, isolated_db: Any) -> None:
    await _save_bank(client)
    await isolated_db.reset_database()
    got = (await client.get("/api/v1/fact-bank")).json()
    assert got["fact_bank"]["experiences"] == []


# -- tailoring ------------------------------------------------------------------


async def test_preview_with_bank_swaps_title_bullets_and_skills_then_confirms(
    client: AsyncClient,
    master: dict[str, Any],
    job: dict[str, Any],
    isolated_db: Any,
    refine: AsyncMock,
) -> None:
    await _save_bank(client)
    data = await _preview(client, master, job)

    role = data["resume_preview"]["workExperience"][0]
    assert role["title"] == "Product Manager"
    # Two bullets, as in the master: the two best-scored of master + bank.
    assert role["description"] == [
        "Built dashboards in SQL",
        "Owned the roadmap with five stakeholders",
    ]
    skills = data["resume_preview"]["additional"]["technicalSkills"]
    assert "Figma" in skills and "Kubernetes" not in skills

    usage = data["fact_bank"]
    assert usage["entries_matched"] == 1
    assert usage["titles_changed"] == [
        {
            "company": "Acme Inc.",
            "from_title": "Data Analyst",
            "to_title": "Product Manager",
        }
    ]
    assert usage["bullets_offered"] == 2
    assert usage["bullets_used"] == 1
    assert usage["skills_added"] == ["Figma"]
    assert data["bullet_selection"]["bullets_before"] == 4
    assert data["bullet_selection"]["bullets_after"] == 2

    # Refinement is grounded in the master widened with the bank.
    grounding = refine.call_args.kwargs["master_resume"]
    assert BANK_BULLETS[0] in grounding["workExperience"][0]["description"]

    confirm = await client.post(
        "/api/v1/resumes/improve/confirm",
        json={
            "resume_id": master["resume_id"],
            "job_id": job["job_id"],
            "preview_id": data["preview_id"],
            "improved_data": data["resume_preview"],
            "improvements": data["improvements"],
        },
    )
    assert confirm.status_code == 200, confirm.text
    saved = await isolated_db.get_resume(confirm.json()["data"]["resume_id"])
    saved_role = saved["processed_data"]["workExperience"][0]
    assert saved_role["title"] == "Product Manager"
    assert BANK_BULLETS[0] in saved_role["description"]
    # The master itself is untouched.
    stored_master = await isolated_db.get_resume(master["resume_id"])
    assert (
        stored_master["processed_data"]["workExperience"][0]["title"] == "Data Analyst"
    )


async def test_confirm_rejects_bank_facts_when_the_preview_did_not_use_the_bank(
    client: AsyncClient, master: dict[str, Any], job: dict[str, Any]
) -> None:
    await _save_bank(client)
    data = await _preview(client, master, job, use_fact_bank=False)
    assert data["fact_bank"] is None
    preview = data["resume_preview"]
    assert preview["workExperience"][0]["title"] == "Data Analyst"
    # Smuggling a bank bullet into the confirm payload is caught.
    preview["workExperience"][0]["description"][1] = BANK_BULLETS[0]
    confirm = await client.post(
        "/api/v1/resumes/improve/confirm",
        json={
            "resume_id": master["resume_id"],
            "job_id": job["job_id"],
            "preview_id": data["preview_id"],
            "improved_data": preview,
            "improvements": data["improvements"],
        },
    )
    assert confirm.status_code == 400, confirm.text


async def test_request_default_follows_the_enabled_flag(
    client: AsyncClient,
    master: dict[str, Any],
    job: dict[str, Any],
    pipeline: AsyncMock,
) -> None:
    await _save_bank(client, enabled=False)
    data = await _preview(client, master, job)
    assert data["fact_bank"] is None
    assert data["bullet_selection"] is None
    assert data["resume_preview"]["workExperience"][0]["description"] == MASTER_BULLETS
    pipeline.assert_not_called()

    data = await _preview(client, master, job, use_fact_bank=True)
    assert data["fact_bank"]["bullets_used"] == 1


async def test_empty_bank_leaves_tailoring_unchanged(
    client: AsyncClient,
    master: dict[str, Any],
    job: dict[str, Any],
    pipeline: AsyncMock,
) -> None:
    data = await _preview(client, master, job, use_fact_bank=True)
    assert data["fact_bank"] is None
    assert data["bullet_selection"] is None
    pipeline.assert_not_called()

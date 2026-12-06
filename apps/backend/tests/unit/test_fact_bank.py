"""Fact bank: normalizing, merging resumes in, and widening a master for a job."""

import copy
from typing import Any

import pytest

from app.schemas.fact_bank import MAX_BULLETS_PER_LIST
from app.services.bullet_selector import select_bullets
from app.services.fact_bank import (
    EMPTY_ENTRY_BULLET_CAP,
    augment_with_fact_bank,
    build_fact_bank_source,
    company_key,
    count_bank_bullets_used,
    is_bank_empty,
    merge_resume_into_bank,
    normalize_bank,
)

JOB_KEYWORDS: dict[str, Any] = {
    "role": "Product Manager",
    "required_skills": ["SQL", "A/B testing"],
    "preferred_skills": ["Figma"],
    "keywords": ["roadmap", "stakeholders"],
}
JOB_DESCRIPTION = (
    "Product Manager. Own the roadmap with stakeholders. SQL and A/B testing "
    "required; Figma a plus."
)


def _master() -> dict[str, Any]:
    return {
        "personalInfo": {"name": "Ada"},
        "workExperience": [
            {
                "id": 1,
                "title": "Data Analyst",
                "company": "Acme Inc.",
                "years": "2021 - 2023",
                "description": ["Built dashboards in SQL", "Cleaned survey data"],
                "descriptionStyles": ["bullet", "plain"],
            },
            {
                "id": 2,
                "title": "Barista",
                "company": "Cafe",
                "years": "2019 - 2020",
                "description": ["Served coffee"],
            },
        ],
        "personalProjects": [
            {"id": 1, "name": "Budget App", "description": ["Shipped an iOS app"]}
        ],
        "additional": {"technicalSkills": ["Python"]},
    }


def _bank() -> dict[str, Any]:
    return {
        "experiences": [
            {
                "company": "ACME",
                "years": "2021 - 2023",
                "versions": [
                    {
                        "title": "Product Manager",
                        "bullets": [
                            "Owned the roadmap with five stakeholders",
                            "Ran A/B testing on onboarding",
                        ],
                        "source": "PM resume",
                    },
                    {
                        "title": "Data Analyst",
                        "bullets": ["Built dashboards in SQL.", "Automated reports"],
                        "source": "Data resume",
                    },
                ],
            },
            {
                "company": "Elsewhere",
                "versions": [{"title": "Intern", "bullets": ["Filed things"]}],
            },
        ],
        "projects": [
            {"name": "budget app", "bullets": ["Interviewed 20 users in Figma tests"]}
        ],
        "skills": ["Figma", "Kubernetes", "python"],
    }


# -- keys and normalizing ------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Acme Inc.", "ACME"),
        ("Acme, Ltd", "acme"),
        ("Foo Bar GmbH", "foo-bar"),
        ("Société Générale SA", "société générale"),
    ],
)
def test_company_key_ignores_case_punctuation_and_legal_form(a: str, b: str) -> None:
    assert company_key(a) == company_key(b)


def test_company_key_tells_different_employers_apart() -> None:
    assert company_key("Acme") != company_key("Acme Labs")


def test_company_key_keeps_a_lone_suffix_word() -> None:
    assert company_key("Co") == "co"


def test_normalize_drops_blanks_dedups_and_sets_ids() -> None:
    bank = normalize_bank(
        {
            "experiences": [
                {
                    "company": "  Acme ",
                    "versions": [
                        {"title": "", "bullets": ["  ", ""]},
                        {"title": "PM", "bullets": ["Did X", "did x!", " Did Y "]},
                    ],
                },
                {"company": "", "versions": []},
            ],
            "projects": [{"name": "", "bullets": []}],
            "skills": ["SQL", "sql ", " ", "Go"],
        }
    )
    assert len(bank["experiences"]) == 1
    exp = bank["experiences"][0]
    assert exp["company"] == "Acme" and exp["id"]
    assert [v["title"] for v in exp["versions"]] == ["PM"]
    assert exp["versions"][0]["bullets"] == ["Did X", "Did Y"]
    assert exp["versions"][0]["id"]
    assert bank["projects"] == []
    assert bank["skills"] == ["SQL", "Go"]


def test_is_bank_empty() -> None:
    assert is_bank_empty(None)
    assert is_bank_empty({"skills": ["  "]})
    assert not is_bank_empty({"skills": ["SQL"]})


# -- merging -------------------------------------------------------------------


def test_merge_groups_by_company_and_adds_versions() -> None:
    bank, first = merge_resume_into_bank(None, _master(), "Master")
    assert first.experiences_added == 2
    assert first.versions_added == 2
    assert first.bullets_added == 4
    assert first.projects_added == 1
    assert first.skills_added == 1

    other = {
        "workExperience": [
            {
                "title": "Product Manager",
                "company": "Acme",
                "years": "2021 - 2023",
                "description": ["Owned the roadmap", "Built dashboards in SQL"],
            },
            {
                "title": "Data analyst",  # same title, other case: same version
                "company": "ACME INC",
                "years": "2021 - 2023",
                "description": ["Built dashboards in SQL", "Automated reports"],
            },
        ],
        "additional": {"technicalSkills": ["python", "Figma"]},
    }
    bank, second = merge_resume_into_bank(bank, other, "PM resume")
    assert second.experiences_added == 0
    assert second.versions_added == 1
    # PM version: 2 new; Data Analyst version: only "Automated reports" is new.
    assert second.bullets_added == 3
    assert second.skills_added == 1
    acme = bank["experiences"][0]
    assert [v["title"] for v in acme["versions"]] == ["Data Analyst", "Product Manager"]
    assert acme["versions"][1]["source"] == "PM resume"
    assert acme["versions"][0]["bullets"] == [
        "Built dashboards in SQL",
        "Cleaned survey data",
        "Automated reports",
    ]
    assert bank["skills"] == ["Python", "Figma"]


def test_merge_does_not_modify_its_inputs() -> None:
    original = _bank()
    snapshot = copy.deepcopy(original)
    resume = _master()
    resume_snapshot = copy.deepcopy(resume)
    merge_resume_into_bank(original, resume, "x")
    assert original == snapshot
    assert resume == resume_snapshot


def test_merge_respects_the_bullet_limit() -> None:
    many = [f"Bullet number {i}" for i in range(MAX_BULLETS_PER_LIST + 5)]
    bank, summary = merge_resume_into_bank(
        None,
        {"workExperience": [{"title": "T", "company": "C", "description": many}]},
        "x",
    )
    assert summary.bullets_added == MAX_BULLETS_PER_LIST
    assert len(bank["experiences"][0]["versions"][0]["bullets"]) == MAX_BULLETS_PER_LIST


def test_merge_prefers_the_role_with_the_same_dates() -> None:
    bank = {
        "experiences": [
            {"company": "Acme", "years": "2015 - 2017", "versions": []},
            {"company": "Acme", "years": "2021 - 2023", "versions": []},
        ]
    }
    merged, _ = merge_resume_into_bank(
        bank,
        {
            "workExperience": [
                {"title": "PM", "company": "Acme", "years": "2021 - 2023"}
            ]
        },
        "x",
    )
    assert merged["experiences"][0]["versions"] == []
    assert merged["experiences"][1]["versions"][0]["title"] == "PM"


# -- widening a master ---------------------------------------------------------


def test_augment_picks_the_best_fitting_title_and_offers_bullets() -> None:
    result = augment_with_fact_bank(_master(), _bank(), JOB_DESCRIPTION, JOB_KEYWORDS)
    acme = result.data["workExperience"][0]
    assert acme["title"] == "Product Manager"
    # Master bullets stay first; the chosen version's bullets come next; the
    # duplicate ("Built dashboards in SQL.") is not offered twice.
    assert acme["description"] == [
        "Built dashboards in SQL",
        "Cleaned survey data",
        "Owned the roadmap with five stakeholders",
        "Ran A/B testing on onboarding",
        "Automated reports",
    ]
    assert acme["descriptionStyles"] == [
        "bullet",
        "plain",
        "bullet",
        "bullet",
        "bullet",
    ]
    assert result.entry_caps[("workExperience", 0)] == 2
    assert result.usage.titles_changed[0].from_title == "Data Analyst"
    assert result.usage.titles_changed[0].to_title == "Product Manager"
    # Roles only in the bank are not added; unmatched master roles are untouched.
    assert [e["company"] for e in result.data["workExperience"]] == [
        "Acme Inc.",
        "Cafe",
    ]
    assert result.data["workExperience"][1] == _master()["workExperience"][1]


def test_augment_keeps_the_master_title_on_a_tie() -> None:
    keywords = {"role": "Chef", "keywords": []}
    result = augment_with_fact_bank(_master(), _bank(), "Chef wanted", keywords)
    assert result.data["workExperience"][0]["title"] == "Data Analyst"
    assert result.usage.titles_changed == []
    # Bullets are still offered: first the "Data Analyst" version's new one,
    # then the other version's.
    assert result.data["workExperience"][0]["description"][2:] == [
        "Automated reports",
        "Owned the roadmap with five stakeholders",
        "Ran A/B testing on onboarding",
    ]


def test_augment_adds_only_skills_the_job_asks_for() -> None:
    result = augment_with_fact_bank(_master(), _bank(), JOB_DESCRIPTION, JOB_KEYWORDS)
    # Figma is in the job; Kubernetes is not; python is already there.
    assert result.data["additional"]["technicalSkills"] == ["Python", "Figma"]
    assert result.usage.skills_added == ["Figma"]


def test_augment_widens_matching_projects() -> None:
    result = augment_with_fact_bank(_master(), _bank(), JOB_DESCRIPTION, JOB_KEYWORDS)
    assert result.data["personalProjects"][0]["description"] == [
        "Shipped an iOS app",
        "Interviewed 20 users in Figma tests",
    ]
    assert result.entry_caps[("personalProjects", 0)] == 1
    assert result.usage.bullets_offered == 4
    assert result.usage.entries_matched == 2


def test_augment_gives_an_empty_master_role_a_small_cap() -> None:
    master = _master()
    master["workExperience"][0]["description"] = []
    master["workExperience"][0]["descriptionStyles"] = []
    result = augment_with_fact_bank(master, _bank(), JOB_DESCRIPTION, JOB_KEYWORDS)
    assert result.entry_caps[("workExperience", 0)] == EMPTY_ENTRY_BULLET_CAP


def test_augment_with_an_empty_or_unrelated_bank_changes_nothing() -> None:
    for bank in (None, {}, {"experiences": [{"company": "Nobody", "versions": []}]}):
        result = augment_with_fact_bank(_master(), bank, JOB_DESCRIPTION, JOB_KEYWORDS)
        assert not result.changed
        assert result.data == _master()


def test_augment_does_not_modify_the_master() -> None:
    master = _master()
    snapshot = copy.deepcopy(master)
    augment_with_fact_bank(master, _bank(), JOB_DESCRIPTION, JOB_KEYWORDS)
    assert master == snapshot


# -- selection with per-entry caps --------------------------------------------


def test_select_bullets_entry_caps_keep_the_master_count() -> None:
    result = augment_with_fact_bank(_master(), _bank(), JOB_DESCRIPTION, JOB_KEYWORDS)
    scores = {
        ("workExperience", 0, 0): 50.0,  # Built dashboards in SQL
        ("workExperience", 0, 1): 0.0,  # Cleaned survey data
        ("workExperience", 0, 2): 90.0,  # Owned the roadmap ...
        ("workExperience", 0, 3): 10.0,
        ("workExperience", 0, 4): 5.0,
    }
    selection = select_bullets(result.data, scores, None, result.entry_caps)
    acme = selection.data["workExperience"][0]
    assert acme["description"] == [
        "Built dashboards in SQL",
        "Owned the roadmap with five stakeholders",
    ]
    assert acme["descriptionStyles"] == ["bullet", "bullet"]
    # Entries without a cap keep everything.
    assert selection.data["workExperience"][1]["description"] == ["Served coffee"]
    assert count_bank_bullets_used(result, selection.data) == 1


def test_select_bullets_the_tighter_cap_wins() -> None:
    result = augment_with_fact_bank(_master(), _bank(), JOB_DESCRIPTION, JOB_KEYWORDS)
    selection = select_bullets(result.data, {}, 1, result.entry_caps)
    assert len(selection.data["workExperience"][0]["description"]) == 1
    selection = select_bullets(result.data, {}, 4, result.entry_caps)
    assert len(selection.data["workExperience"][0]["description"]) == 2


# -- agent-mode source ----------------------------------------------------------


def test_build_fact_bank_source_is_deterministic_and_keeps_length() -> None:
    first, usage = build_fact_bank_source(
        _master(), _bank(), JOB_DESCRIPTION, JOB_KEYWORDS
    )
    second, _ = build_fact_bank_source(
        _master(), _bank(), JOB_DESCRIPTION, JOB_KEYWORDS
    )
    assert first == second
    assert usage is not None
    acme = first["workExperience"][0]
    assert acme["title"] == "Product Manager"
    assert len(acme["description"]) == 2
    # Keyword scoring prefers bullets naming job terms (roadmap/stakeholders, SQL, A/B testing).
    assert "Cleaned survey data" not in acme["description"]
    assert usage.bullets_used >= 1


def test_build_fact_bank_source_without_changes_returns_the_master() -> None:
    source, usage = build_fact_bank_source(
        _master(), None, JOB_DESCRIPTION, JOB_KEYWORDS
    )
    assert usage is None
    assert source == _master()

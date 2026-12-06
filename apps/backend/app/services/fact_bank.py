"""Fact bank: fold resumes into it, and widen a master resume with it for one job.

The master resume still decides which roles and projects appear. For each of
them the bank can offer a better-fitting title (one of the role's versions)
and more bullets; bank skills join only when the job asks for them. Bullets are
then chosen by relevance downstream (``tailor_selection.run_bullet_selection``
in the app, ``bullet_scoring.keyword_scores`` in agent mode), capped per role at
the master's own bullet count so a resume does not grow.

Every decision in this module is deterministic and unit-tested; nothing here
calls an LLM.
"""

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from app.schemas.fact_bank import (
    MAX_BANK_EXPERIENCES,
    MAX_BANK_PROJECTS,
    MAX_BANK_SKILLS,
    MAX_BULLETS_PER_LIST,
    MAX_VERSIONS_PER_EXPERIENCE,
    FactBank,
    FactBankMergeSummary,
    FactBankTitleChange,
    FactBankUsage,
)
from app.services.bullet_scoring import job_terms, keyword_scores
from app.services.bullet_selector import EntryKey, select_bullets
from app.services.text_match import keyword_in_text, normalize_skill_key

# A master role with no bullets of its own takes up to this many from the bank.
EMPTY_ENTRY_BULLET_CAP = 3

# Legal-form words ignored when matching employers ("Acme Inc." == "Acme").
_COMPANY_SUFFIXES = frozenset(
    {
        "ab",
        "ag",
        "as",
        "bv",
        "co",
        "company",
        "corp",
        "corporation",
        "gmbh",
        "inc",
        "incorporated",
        "kg",
        "llc",
        "llp",
        "ltd",
        "limited",
        "nv",
        "oy",
        "plc",
        "pty",
        "sa",
        "sas",
        "se",
        "spa",
        "srl",
    }
)

BankBulletKey = tuple[str, int, str]  # (section, entry_index, text_key)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


def text_key(text: str) -> str:
    """Identity of a bullet, title or name: case, spacing and punctuation ignored."""
    return "".join(_words(text))


def company_key(name: str) -> str:
    """Identity of an employer: like text_key, without a trailing legal form."""
    words = _words(name)
    while len(words) > 1 and words[-1] in _COMPANY_SUFFIXES:
        words.pop()
    return "".join(words)


def _new_id() -> str:
    return uuid4().hex[:12]


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _clean_list(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return [text for text in (_clean(value) for value in values) if text]


def _add_unique(target: list[str], items: list[str], limit: int) -> int:
    """Append items whose text_key is new to target, up to limit; return the count."""
    seen = {text_key(item) for item in target}
    added = 0
    for item in items:
        key = text_key(item)
        if not key or key in seen or len(target) >= limit:
            continue
        target.append(item)
        seen.add(key)
        added += 1
    return added


# -- Normalizing and merging -------------------------------------------------


def normalize_bank(bank: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and tidy a bank: trimmed text, no blank or duplicate rows, ids set.

    Returns a new dict; the input is not modified.
    """
    model = FactBank.model_validate(bank or {})
    experiences: list[dict[str, Any]] = []
    for exp in model.experiences:
        versions: list[dict[str, Any]] = []
        for version in exp.versions:
            bullets: list[str] = []
            _add_unique(bullets, _clean_list(version.bullets), MAX_BULLETS_PER_LIST)
            title = _clean(version.title)
            if not title and not bullets:
                continue
            versions.append(
                {
                    "id": _clean(version.id) or _new_id(),
                    "title": title,
                    "bullets": bullets,
                    "source": _clean(version.source),
                }
            )
        company = _clean(exp.company)
        if not company and not versions:
            continue
        experiences.append(
            {
                "id": _clean(exp.id) or _new_id(),
                "company": company,
                "location": _clean(exp.location),
                "years": _clean(exp.years),
                "versions": versions,
            }
        )
    projects: list[dict[str, Any]] = []
    for project in model.projects:
        bullets = []
        _add_unique(bullets, _clean_list(project.bullets), MAX_BULLETS_PER_LIST)
        name = _clean(project.name)
        if not name and not bullets:
            continue
        projects.append(
            {
                "id": _clean(project.id) or _new_id(),
                "name": name,
                "role": _clean(project.role),
                "years": _clean(project.years),
                "bullets": bullets,
            }
        )
    skills: list[str] = []
    seen_skills: set[str] = set()
    for skill in _clean_list(model.skills):
        key = normalize_skill_key(skill)
        if key not in seen_skills:
            seen_skills.add(key)
            skills.append(skill)
    return {"experiences": experiences, "projects": projects, "skills": skills}


def is_bank_empty(bank: dict[str, Any] | None) -> bool:
    normalized = normalize_bank(bank)
    return not (
        normalized["experiences"] or normalized["projects"] or normalized["skills"]
    )


def _find_experience(
    experiences: list[dict[str, Any]], company: str, years: str
) -> dict[str, Any] | None:
    """The bank role at this employer; with several, the one with the same dates."""
    key = company_key(company)
    if not key:
        return None
    matches = [exp for exp in experiences if company_key(exp.get("company", "")) == key]
    if not matches:
        return None
    same_years = [
        exp for exp in matches if text_key(exp.get("years", "")) == text_key(years)
    ]
    return (same_years or matches)[0]


def _find_project(projects: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    key = text_key(name)
    if not key:
        return None
    return next(
        (project for project in projects if text_key(project.get("name", "")) == key),
        None,
    )


def merge_resume_into_bank(
    bank: dict[str, Any] | None, resume_data: dict[str, Any], source: str
) -> tuple[dict[str, Any], FactBankMergeSummary]:
    """Fold one resume into the bank.

    Each role joins the bank role at the same employer (a new one if none),
    as a new version unless a version with the same title exists, in which
    case its new bullets join that version. Projects match by name; technical
    skills are added once. Nothing already in the bank is changed or removed.
    """
    result = normalize_bank(bank)
    summary = FactBankMergeSummary()
    label = _clean(source)

    for entry in resume_data.get("workExperience") or []:
        if not isinstance(entry, dict):
            continue
        company = _clean(entry.get("company"))
        title = _clean(entry.get("title"))
        years = _clean(entry.get("years"))
        bullets = _clean_list(entry.get("description"))
        if not company and not title and not bullets:
            continue
        exp = _find_experience(result["experiences"], company, years)
        if exp is None:
            if len(result["experiences"]) >= MAX_BANK_EXPERIENCES:
                continue
            exp = {
                "id": _new_id(),
                "company": company,
                "location": _clean(entry.get("location")),
                "years": years,
                "versions": [],
            }
            result["experiences"].append(exp)
            summary.experiences_added += 1
        else:
            exp["location"] = exp["location"] or _clean(entry.get("location"))
            exp["years"] = exp["years"] or years
        version = next(
            (v for v in exp["versions"] if text_key(v["title"]) == text_key(title)),
            None,
        )
        if version is None:
            if len(exp["versions"]) >= MAX_VERSIONS_PER_EXPERIENCE:
                continue
            version = {"id": _new_id(), "title": title, "bullets": [], "source": label}
            exp["versions"].append(version)
            summary.versions_added += 1
        summary.bullets_added += _add_unique(
            version["bullets"], bullets, MAX_BULLETS_PER_LIST
        )

    for entry in resume_data.get("personalProjects") or []:
        if not isinstance(entry, dict):
            continue
        name = _clean(entry.get("name"))
        bullets = _clean_list(entry.get("description"))
        if not name and not bullets:
            continue
        project = _find_project(result["projects"], name)
        if project is None:
            if len(result["projects"]) >= MAX_BANK_PROJECTS:
                continue
            project = {
                "id": _new_id(),
                "name": name,
                "role": _clean(entry.get("role")),
                "years": _clean(entry.get("years")),
                "bullets": [],
            }
            result["projects"].append(project)
            summary.projects_added += 1
        summary.bullets_added += _add_unique(
            project["bullets"], bullets, MAX_BULLETS_PER_LIST
        )

    additional = resume_data.get("additional")
    skills = additional.get("technicalSkills") if isinstance(additional, dict) else []
    seen = {normalize_skill_key(skill) for skill in result["skills"]}
    for skill in _clean_list(skills):
        key = normalize_skill_key(skill)
        if key in seen or len(result["skills"]) >= MAX_BANK_SKILLS:
            continue
        result["skills"].append(skill)
        seen.add(key)
        summary.skills_added += 1

    return result, summary


# -- Widening a master for one job -------------------------------------------


@dataclass
class FactBankAugmentation:
    """A master widened with bank facts, before bullet selection."""

    data: dict[str, Any]
    # Per-role bullet caps for select_bullets: the master's own count.
    entry_caps: dict[EntryKey, int] = field(default_factory=dict)
    bank_bullets: set[BankBulletKey] = field(default_factory=set)
    usage: FactBankUsage = field(default_factory=FactBankUsage)

    @property
    def changed(self) -> bool:
        return bool(
            self.usage.titles_changed
            or self.usage.bullets_offered
            or self.usage.skills_added
        )


def _title_score(title: str, role_words: set[str], terms: set[str]) -> int:
    """How well a title fits the job: shared role words count double, job terms once."""
    shared_role_words = len(role_words & set(_words(title)))
    term_hits = sum(1 for term in terms if keyword_in_text(term, title))
    return 2 * shared_role_words + term_hits


def _best_title(
    current: str, candidates: list[str], job_keywords: dict[str, Any]
) -> str:
    """The candidate that fits the job best; the current title wins every tie."""
    role = job_keywords.get("role")
    role_words = set(_words(role)) if isinstance(role, str) else set()
    terms = job_terms(job_keywords)
    best, best_score = current, _title_score(current, role_words, terms)
    for candidate in candidates:
        score = _title_score(candidate, role_words, terms)
        if score > best_score:
            best, best_score = candidate, score
    return best


def _extend_rows(entry: dict[str, Any], bullets: list[str]) -> None:
    """Append bullets to an entry, keeping descriptionStyles the same length."""
    description = entry["description"]
    styles = entry.get("descriptionStyles")
    if isinstance(styles, list) and styles:
        entry["descriptionStyles"] = [
            styles[i] if i < len(styles) else "bullet" for i in range(len(description))
        ] + ["bullet"] * len(bullets)
    description.extend(bullets)


def _offer_bullets(
    augmentation: FactBankAugmentation,
    section: str,
    entry_index: int,
    entry: dict[str, Any],
    candidates: list[str],
) -> None:
    if not isinstance(entry.get("description"), list):
        entry["description"] = []
    description: list[str] = entry["description"]
    own = len(description)
    seen = {text_key(row) for row in description if isinstance(row, str)}
    new: list[str] = []
    for bullet in candidates:
        key = text_key(bullet)
        if key and key not in seen:
            seen.add(key)
            new.append(bullet)
            augmentation.bank_bullets.add((section, entry_index, key))
    if not new:
        return
    augmentation.entry_caps[(section, entry_index)] = own or min(
        EMPTY_ENTRY_BULLET_CAP, len(new)
    )
    _extend_rows(entry, new)
    augmentation.usage.bullets_offered += len(new)


def _skill_wanted(skill: str, job_description: str, terms: set[str]) -> bool:
    key = normalize_skill_key(skill)
    return keyword_in_text(skill, job_description) or any(
        normalize_skill_key(term) == key for term in terms
    )


def augment_with_fact_bank(
    master: dict[str, Any],
    bank: dict[str, Any] | None,
    job_description: str,
    job_keywords: dict[str, Any],
) -> FactBankAugmentation:
    """Widen a master resume with bank facts that fit this job.

    For every master role the bank also has (same employer), the title becomes
    the best-fitting of the master's title and the bank versions' titles, and
    every bank bullet for the role not already present joins the role (first
    those of the version with the role's title). Projects gain bank bullets the same way. Bank
    skills join only when the job description or its keywords name them.
    Roles and projects only in the bank are not added.
    """
    data = copy.deepcopy(master)
    augmentation = FactBankAugmentation(data=data)
    normalized = normalize_bank(bank)

    entries = data.get("workExperience")
    for entry_index, entry in enumerate(entries if isinstance(entries, list) else []):
        if not isinstance(entry, dict):
            continue
        exp = _find_experience(
            normalized["experiences"],
            _clean(entry.get("company")),
            _clean(entry.get("years")),
        )
        if exp is None:
            continue
        augmentation.usage.entries_matched += 1
        current = _clean(entry.get("title"))
        titles = [v["title"] for v in exp["versions"] if v["title"]]
        best = _best_title(current, titles, job_keywords)
        if text_key(best) != text_key(current):
            entry["title"] = best
            augmentation.usage.titles_changed.append(
                FactBankTitleChange(
                    company=_clean(entry.get("company")),
                    from_title=current,
                    to_title=best,
                )
            )
        # The version presenting the role under the title it now has goes first.
        chosen = next(
            (v for v in exp["versions"] if text_key(v["title"]) == text_key(best)),
            None,
        )
        ordered = ([chosen] if chosen else []) + [
            v for v in exp["versions"] if v is not chosen
        ]
        candidates = [bullet for version in ordered for bullet in version["bullets"]]
        _offer_bullets(augmentation, "workExperience", entry_index, entry, candidates)

    projects = data.get("personalProjects")
    for entry_index, entry in enumerate(projects if isinstance(projects, list) else []):
        if not isinstance(entry, dict):
            continue
        project = _find_project(normalized["projects"], _clean(entry.get("name")))
        if project is None:
            continue
        augmentation.usage.entries_matched += 1
        _offer_bullets(
            augmentation, "personalProjects", entry_index, entry, project["bullets"]
        )

    terms = job_terms(job_keywords)
    wanted = [
        skill
        for skill in normalized["skills"]
        if _skill_wanted(skill, job_description, terms)
    ]
    if wanted:
        additional = data.get("additional")
        if not isinstance(additional, dict):
            additional = {}
            data["additional"] = additional
        skills = additional.get("technicalSkills")
        if not isinstance(skills, list):
            skills = []
            additional["technicalSkills"] = skills
        present = {normalize_skill_key(s) for s in skills if isinstance(s, str)}
        for skill in wanted:
            key = normalize_skill_key(skill)
            if key not in present:
                skills.append(skill)
                present.add(key)
                augmentation.usage.skills_added.append(skill)

    return augmentation


def count_bank_bullets_used(
    augmentation: FactBankAugmentation, selected: dict[str, Any]
) -> int:
    """How many bank bullets survived bullet selection (entry indexes are stable)."""
    used = 0
    for section in ("workExperience", "personalProjects"):
        entries = selected.get(section)
        for entry_index, entry in enumerate(
            entries if isinstance(entries, list) else []
        ):
            rows = entry.get("description") if isinstance(entry, dict) else None
            for row in rows if isinstance(rows, list) else []:
                if (
                    isinstance(row, str)
                    and (section, entry_index, text_key(row))
                    in augmentation.bank_bullets
                ):
                    used += 1
    return used


def build_fact_bank_source(
    master: dict[str, Any],
    bank: dict[str, Any] | None,
    job_description: str,
    job_keywords: dict[str, Any],
) -> tuple[dict[str, Any], FactBankUsage | None]:
    """The source to tailor from in agent mode: widened, then trimmed back.

    Bullet relevance uses keyword scoring only, so the same inputs always give
    the same source (tailor_and_verify rebuilds it to check the result).
    Returns the master unchanged and None when the bank adds nothing.
    """
    augmentation = augment_with_fact_bank(master, bank, job_description, job_keywords)
    if not augmentation.changed:
        return copy.deepcopy(master), None
    selection = select_bullets(
        augmentation.data,
        keyword_scores(augmentation.data, job_keywords),
        None,
        augmentation.entry_caps,
    )
    augmentation.usage.bullets_used = count_bank_bullets_used(
        augmentation, selection.data
    )
    return selection.data, augmentation.usage

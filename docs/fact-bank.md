# Fact bank

The fact bank stores everything you can truthfully claim about your work that a single master resume doesn't show. Tailoring draws on it, so a tailored resume is built from three inputs: your **master resume**, the **job posting**, and the **fact bank**.

It is modelled on the fact bank in [Resume-Tailor-AI](https://github.com/JaimeYeung/Resume-Tailor-AI). This copy of Resume Matcher adds it; the original project doesn't have it.

- [How it works](#how-it-works) (plain language)
- [Using it](#using-it) (web app and Claude agent mode)
- [Technical reference](#technical-reference) (data, rules, API, files, tests)
- [Limits and follow-ups](#limits-and-follow-ups)

---

## How it works

### What each part does

**The master resume sets the layout.** It decides:
- which jobs and projects appear
- your education and contact details
- how many bullets each job gets

**The fact bank is a pool of extra true facts.** It holds, per employer:
- other titles you've used for the same job (each with its own bullets, called a *version*)
- extra bullets
- project bullets
- skills

It can improve what is in the master, but it never adds a new job.

### What happens when a tailored resume is made

The fact bank is used when it has something in it and its switch is on. A tailored resume is always a new copy: tailoring never changes the master resume or the fact bank.

1. **Matching.** Each job in the master is matched to the same company in the bank. If you worked at one company twice, the dates decide. Projects are matched by name.
2. **Job title.** The tailoring picks whichever title fits the posting best: the master's title or one of the bank's titles for that job. If they fit equally well, the master's title stays.
3. **Bullets.** For each job, the master's bullets and the bank's bullets compete. They are ranked by how well they match the posting, and the best ones are kept, as many as the master had (3 if the master had none for that job). Bank bullets can replace weaker ones, but the resume does not get longer.
4. **Skills.** A skill from the bank is added only if the posting asks for it.
5. **Rewriting.** The AI then rewords everything to fit the posting, using only these facts. A final check rejects anything that is in neither the master nor the bank.

### Example

- **Master resume:** Acme, "Data Analyst", 3 bullets.
- **Fact bank:** Acme, "BI Developer", 4 other bullets (from an older CV), plus the skill "Power BI".
- **Posting:** a BI Developer job that mentions Power BI.

**Result:** at Acme the title becomes "BI Developer". The 3 most relevant of the 7 bullets are kept, and "Power BI" joins the skills. For a pure data-analyst posting, the same bank would probably leave the title alone and keep mostly the master's bullets.

### What the bank won't do

- **Add a job or project that is only in the bank.** If you might ever want it on a resume, put it in the master.
- **Change education or contact details.** Those come only from the master.
- **Match very different company names.** Matching ignores capital letters, spaces, punctuation and a trailing legal form ("Inc", "GmbH", "Ltd" and similar), but "Acme" and "Acme Analytics Group" are different companies.
- **Help in the batch queue.** The tailoring queue (several jobs at once) doesn't use the bank yet. Tailoring one job at a time does.

### How facts get into the bank

- Adding a resume groups its jobs by company.
- A title not yet saved for that job becomes a new **version**; bullets under a title already saved join that version.
- Bullets and skills already in the bank are skipped. Adding never deletes or changes anything.
- You can edit everything by hand on the Fact Bank page.

**Tip:** make your fullest, most up-to-date CV the master, and add your older or alternative CVs to the bank.

---

## Using it

### In the web app

- **Dashboard → Fact Bank** (`/fact-bank`) opens the editor:
  - **Use when tailoring** sets whether the Tailor page's fact bank switch starts on.
  - **Add facts:** from a resume already in the app, from a PDF or DOCX file (needs an AI provider, so it is hidden in agent mode), or by typing.
  - **Experience:** one card per employer, with its versions (title, source, bullets one per line).
  - **Projects** and **Skills** (one per line).
  - **Save** stores everything. Imports save unsaved edits first.
- **Tailor page:** a **Use fact bank** switch appears once the bank has content. The preview then shows a line such as "Fact bank. Titles changed: 1 · Extra bullets used: 2 of 4 · Skills added: 1".

### With Claude (agent mode, no API key)

In agent mode Claude does the AI work through the `resume-matcher` command (see `.claude/skills/resume-matcher/SKILL.md`). Run from the repository root:

```bash
uv run --directory apps/backend resume-matcher <tool> [arguments]
```

| Tool | What it does |
|---|---|
| `get_fact_bank` | Shows the whole bank and its `enabled` flag |
| `add_to_fact_bank resume_data:=@file.json source="<name>"` | Adds a resume's facts to the bank. Adds only; never changes or removes |
| `get_fact_bank_source source_resume_id=<master id> job_id=<job id>` | The master widened with the bank for this job: the resume to tailor from. `fact_bank_usage` says what changed (null when the bank adds nothing) |
| `tailor_and_verify`, `save_tailored_resume`, `validate_tailored_resume` | Take `use_fact_bank` (default `false`). Pass `true` after tailoring from `get_fact_bank_source`, or validation rejects the bank's facts. `validate_tailored_resume` also needs `job_id` |

Workflow per job: `add_job` → `get_fact_bank_source` → write the tailored resume from its `resume_data` → `tailor_and_verify ... use_fact_bank:=true`.

To fill the bank from old CVs: `extract_document_text file_path=/abs/path/old.pdf` → build `resume_data` faithfully → `add_to_fact_bank`.

---

## Technical reference

### Storage

- Table `fact_bank` (`FactBankRecord` in `apps/backend/app/models.py`): one row, `bank_id = "default"`, columns `data` (JSON), `enabled` (bool), `updated_at` (ISO string). Created by `create_all` on start-up, so existing SQLite and PostgreSQL databases gain it automatically.
- `Database.get_fact_bank()` returns `{"data", "enabled", "updated_at"}` (empty bank, `True`, `None` when no row). `Database.save_fact_bank(data, enabled)` replaces the row. `reset_database()` clears it.
- `copy_sqlite_to_postgres` copies it like every other table.

Shape of `data` (`apps/backend/app/schemas/fact_bank.py`):

```json
{
  "experiences": [
    {"id": "…", "company": "Acme", "location": "Berlin", "years": "2021 - 2023",
     "versions": [{"id": "…", "title": "Data Analyst", "bullets": ["…"], "source": "CV 2022.pdf"}]}
  ],
  "projects": [{"id": "…", "name": "Churn model", "role": "Lead", "years": "2022", "bullets": ["…"]}],
  "skills": ["SQL", "Power BI"]
}
```

Limits: 60 experiences, 12 versions each, 40 bullets per list, 40 projects, 300 skills, 1000 characters per bullet, 200 per label.

### Matching and merge rules (`apps/backend/app/services/fact_bank.py`)

- `text_key`: identity of a bullet, title or name; ignores case, spacing and punctuation (NFKC, casefold, word characters only).
- `company_key`: like `text_key`, after dropping trailing legal forms (`_COMPANY_SUFFIXES`: Inc, Ltd, GmbH, AG, BV and others).
- `_find_experience`: the bank role at the same `company_key`; with several, the one with the same `years`.
- `merge_resume_into_bank(bank, resume_data, source)`: per role, a new version unless a version with the same title exists (then its new bullets join it); projects by name; technical skills by `normalize_skill_key`. Returns the new bank and a `FactBankMergeSummary` of counts.

### Widening a master for one job

`augment_with_fact_bank(master, bank, job_description, job_keywords)` returns a `FactBankAugmentation`:

- **Title:** `_best_title` scores each title as 2 × words shared with the job's role + 1 per job term it contains (`job_terms` from `bullet_scoring.py`). The master's current title wins ties.
- **Bullets:** every bank bullet not already in the role is appended (the version holding the chosen title first). `entry_caps[(section, index)]` is the master's own bullet count, or `min(3, new)` when the master had none. Projects work the same way.
- **Skills:** bank skills join `additional.technicalSkills` only when the job description or its keywords name them (`keyword_in_text`).
- `usage` (`FactBankUsage`): `entries_matched`, `titles_changed` (company, from, to), `bullets_offered`, `bullets_used`, `skills_added`. `changed` is false when the bank alters nothing.

### Web app tailoring (`POST /api/v1/resumes/improve/preview`)

In `_improve_preview_flow` (`apps/backend/app/routers/resumes.py`):

1. `_fact_bank_for_request(request.use_fact_bank)` loads the bank; `None` follows the stored `enabled` flag. An empty or unwanted bank is skipped.
2. If the bank changes anything, the widened master replaces the source for the rest of the run.
3. Bullet selection (`run_bullet_selection`, LLM relevance scoring) runs with `entry_caps`. The cap per entry is the tighter of the Tailor page's "bullets per entry" setting and the entry's own cap (`_entry_cap` in `bullet_selector.py`). Then `usage.bullets_used` is counted.
4. The refinement step's grounding master is widened the same way, so bank facts count as true.
5. The preview is registered with the widened source (`register_preview(source_data=…)`), so `POST /improve/confirm` validates against it. A bank bullet in a payload whose preview did not use the bank is still rejected (400).
6. The response carries `data.fact_bank` (the usage) or `null`.

Request field: `ImproveResumeRequest.use_fact_bank: bool | None = None`.

### Agent-mode tailoring

- `build_fact_bank_source` widens the master, then trims it with keyword scoring (`keyword_scores` + `select_bullets`), not an LLM. The same inputs always give the same source, so validation can rebuild it.
- `tailoring_source(source, job, use_fact_bank)` in `mcp_server/tools/_shared.py` is the source every save and validate tool checks against; with `use_fact_bank` it needs the job.

### API (`apps/backend/app/routers/fact_bank.py`, under `/api/v1`)

| Method and path | Body | Result |
|---|---|---|
| `GET /fact-bank` | | `{fact_bank, enabled, updated_at}` |
| `PUT /fact-bank` | `{fact_bank, enabled}` | Replaces the bank; same shape back |
| `POST /fact-bank/merge` | `{resume_data, source}` | Merges structured resume data; adds `summary` |
| `POST /fact-bank/import-resume/{resume_id}` | | Merges a stored resume (source = its title or file name). 404 unknown resume, 422 no structured data |
| `POST /fact-bank/import-file` | multipart `file` (PDF/DOCX) | Parses with the configured AI, then merges. On the AI route (504 on timeout); 502 when the AI can't read it |

### Frontend

| File | Role |
|---|---|
| `apps/frontend/app/(default)/fact-bank/page.tsx` | The editor page |
| `apps/frontend/lib/api/fact-bank.ts` | Types and API calls (`fetchFactBank`, `saveFactBank`, `importResumeIntoFactBank`, `importFileIntoFactBank`, `countFactBank`, `isFactBankEmpty`) |
| `apps/frontend/app/(default)/tailor/page.tsx` | Loads the bank; shows the **Use fact bank** switch when it has content; sends `use_fact_bank` |
| `apps/frontend/lib/api/resume.ts` | `previewImproveResume` option `useFactBank` |
| `apps/frontend/components/tailor/diff-preview-modal.tsx` | `factBankUsage` prop; the usage line |
| `apps/frontend/components/common/resume_previewer_context.tsx` | `fact_bank` on the preview result type |
| `apps/frontend/components/home/swiss-grid.tsx` | Dashboard link |

Translations: `nav.factBank`, `tailor.factBank.*` and the `factBank.*` tree, in all seven locale files (`apps/frontend/messages/*.json`). Count lines use "Label: number" because the translation engine has no plural forms.

### Tests

| File | Covers |
|---|---|
| `apps/backend/tests/unit/test_fact_bank.py` | Keys, merge, title choice and ties, bullet offers and caps, skills, usage counts |
| `apps/backend/tests/integration/test_fact_bank_flow.py` | API endpoints; preview and confirm with the bank; a bank bullet rejected when the bank was not used |
| `apps/backend/tests/integration/test_fact_bank_agent.py` | Agent tools and `use_fact_bank` validation |
| `apps/backend/tests/integration/test_mcp_server.py` | The three new tools are registered |
| `apps/backend/tests/unit/test_database_url.py` | Table copy includes `fact_bank` |

Run: `cd apps/backend && uv run pytest` and `cd apps/frontend && npm run test`.

### Other changed files

- `apps/backend/app/services/bullet_selector.py`, `tailor_selection.py`: per-entry caps (`entry_caps`).
- `apps/backend/app/services/bullet_scoring.py`: `_job_terms` is now public `job_terms`.
- `apps/backend/app/schemas/models.py`: `FactBankUsage`, `FactBankTitleChange`, `use_fact_bank`, `ImproveResumeData.fact_bank`.
- `apps/backend/app/routers/resumes.py`: upload helpers `convert_upload_to_markdown` and `_store_uploaded_resume` split out for reuse by the file import.
- `apps/backend/app/mcp_server/server.py`: server instructions mention the bank.
- `.claude/skills/resume-matcher/SKILL.md`: "Fact bank (optional)" section and the tailoring step.

---

## Limits and follow-ups

- **Queue:** `execute_tailoring_pipeline` (the batch queue) does not use the bank.
- **Bank-only roles and projects** are never added. A possible extension: offer them as suggestions in the preview.
- **Education, certifications, languages and awards** are not in the bank.
- **File import** needs a configured AI provider; in agent mode Claude does it with `add_to_fact_bank`.
- **The agent-mode picker can choose weak bullets.** `build_fact_bank_source` ranks by keyword overlap only. Meta bullets such as "Tools: …" or "Business context: …", and translations of master bullets, can win over the master's strongest bullets. The validator then checks the digits in each entry against only the picked bullets.
  - Workaround: write from master plus bank, keep each entry's numbers within the picked bullets, and add further bank facts afterwards with `update_resume`.
  - A possible fix: score by relevance rather than term overlap, or let the agent name the bullets it used.
- **Master skills are re-added verbatim** by validation, so a typo in a master skill can only be fixed in the tailored copy afterwards.
- **Not upstream:** the original project keeps its agent docs in `docs/agent/`, which its `.gitignore` excludes, so this feature is documented here instead.

### Design decisions

- **The master decides which roles appear.** The bank can't invent employment history, and you stay in control of what a resume shows.
- **Bank bullets compete instead of being added on top.** The resume keeps its length and page fit; the bank only improves relevance.
- **Skills only when the posting asks.** This avoids long, unfocused skill lists.
- **Agent mode uses keyword scoring.** Validation must be able to rebuild exactly the source Claude tailored from.

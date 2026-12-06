# Handoff: where this copy stands

Read this at the start of a session. It says how this copy differs from the original Resume Matcher, how to run it, and what to do next. Last updated 2026-12-06.

## What this copy is

- [Resume Matcher](https://github.com/srbhr/Resume-Matcher), cloned into `~/Desktop/cv-building` and used by its owner to build and tailor their own CV.
- **Added here:** a fact bank. Tailored resumes are built from the master resume, the job posting and the fact bank. Full description: [docs/fact-bank.md](docs/fact-bank.md).
- The work is on the branch `feature/fact-bank`, backed up to the owner's public fork: <https://github.com/MehmetEmirKavukcu/Resume-Matcher> (git remote `fork`; the branch tracks `fork/feature/fact-bank`, so a plain `git push` backs up new commits). `origin` is the original project: fetch updates from it, never push to it.

## Running it

- The backend needs a **final Python 3.14** (uv-managed 3.14.10 works). Python 3.14.0b2 crashes on start-up, and 3.15 fails to install (onnxruntime has no 3.15 build). `.python-version` says `3.14`. uv 0.13 or newer.
- **In the Claude desktop app:** start both servers from the Browser pane with `preview_start` names `backend` and `frontend`, defined in `.claude/launch.json`. That file is not in git (`.claude/*` is ignored); recreate it if it's missing:

  ```json
  {
    "version": "0.0.1",
    "configurations": [
      {"name": "backend", "runtimeExecutable": "uv", "runtimeArgs": ["--directory", "apps/backend", "run", "app"], "port": 8000},
      {"name": "frontend", "runtimeExecutable": "npm", "runtimeArgs": ["--prefix", "apps/frontend", "run", "dev"], "port": 3000}
    ]
  }
  ```

- **From a terminal**, run each in its own window, from the repository root:

  ```bash
  cd apps/backend && uv run app
  ```

  ```bash
  cd apps/frontend && npm run dev
  ```

- Check: `curl -s http://localhost:3000/api/v1/health` should answer `{"status":"healthy"}`. The app is at <http://localhost:3000>.

## AI setup: agent mode, no API key

- The app is in **agent mode** (provider `agent`). Claude, through the owner's Claude Pro subscription in Claude Code, does all the AI work. Follow the `/resume-matcher` skill ([.claude/skills/resume-matcher/SKILL.md](.claude/skills/resume-matcher/SKILL.md)), which uses the `resume-matcher` command:

  ```bash
  uv run --directory apps/backend resume-matcher <tool> [arguments]
  ```

- Don't ask for an API key. `apps/backend/.env` holds an unused placeholder OpenAI key.
- The app's own AI buttons show a prompt to paste to Claude. Uploading a file on the Fact Bank page is hidden in agent mode: Claude adds files with `add_to_fact_bank`.
- To switch back to a paid provider: Settings → LLM configuration.

## Current state

As of 2026-12-06:

- **Master resume:** one, in German.
- **Fact bank:** filled with 9 roles, 3 projects and 87 skills from older CVs, the owner's project notes, LinkedIn and facts given in chat. Bank bullets are in English.
- **Jobs:** one job tailored. Its resume is 2 pages and verified with no issues.
- **Personal details are in `jobs/.work/SESSION-NOTES.md`** (gitignored): resume and job ids, what each CV says and why, the owner's wording decisions, open typos in the master, and where the transcripts are. Read it before tailoring.

Check what is there now (it changes as work happens):

```bash
uv run --directory apps/backend resume-matcher get_status
```

```bash
uv run --directory apps/backend resume-matcher get_fact_bank
```

```bash
uv run --directory apps/backend resume-matcher list_resumes
```

## Next steps

1. **Tailor per job.** The job is pasted in chat or saved in `jobs/`.
   1. `add_job` with keywords.
   2. `get_fact_bank_source`.
   3. Write the tailored resume, following the session notes and "Tailoring: what works" below.
   4. `validate_tailored_resume`, then `tailor_and_verify … use_fact_bank:=true` once.
   5. Fix issues and run two writing rounds.
   6. Give the owner the summary table (see the skill).
2. **New facts.** When the owner gives a new fact in chat, add it with `add_to_fact_bank`. Keep company names the same as in the master, or the roles won't match. The owner can review the bank at <http://localhost:3000/fact-bank>.
3. **Master fixes.** The master still has typos, listed in the session notes. Fix them only with the owner's OK.

## Tailoring: what works

Learned on the first tailored resume.

- **Write from master plus bank, not from the picker alone.** `get_fact_bank_source` ranks bullets by keyword overlap only. It can drop the strongest master bullets and pick the bank's "Tools: …" and "Business context: …" bullets instead.
  - The validator checks the digits in each entry against only the bullets the picker chose for it, so keep each entry's numbers within those.
  - Dry-run with `validate_tailored_resume` (it writes nothing), then call `tailor_and_verify` once.
  - Add further bank numbers and facts afterwards with `update_resume`, which doesn't validate. Check every grounding warning against the master or the bank.
- **Fix in the copy, after saving.** Some things can't be set at tailoring time; change them in the tailored copy with `update_resume` after `tailor_and_verify`:
  - The validator re-adds every master skill verbatim, so a typo in a master skill comes back.
  - Education, languages, certifications and new projects aren't in the bank, and the validator keeps them as in the master.
- **Page fit:** the `swiss-single` template gives 3 pages by default.
  - `print_settings {"compactMode": true, "itemSpacing": 1}` gives 2. Pass it to `verify_resume` and `export_resume_pdf`; in the editor, set the same before Download.
  - Trimming page 1 doesn't help when a section already starts on page 2.
- **Keywords match whole terms** (`keyword_in_text`), so use the posting's exact spelling: "Data Lake" needs the space, and "Datenpipelines" doesn't match "Daten-Pipelines".
- **ATS parse check:** the section-heading check doesn't know German headings (Berufserfahrung, Ausbildung), so that finding is a false alarm on a German CV.
- **Reading files:**
  - `pdftoppm` (poppler) isn't installed, so read the whole exported PDF, not single pages.
  - A job PDF printed from a browser may have no text layer; open the posting's URL in the built-in browser instead.

## Personal data: never commit

- `apps/backend/data/` (database, `config.json`, `.secret_key`) and `jobs/` (job postings, scratch files in `jobs/.work/`) hold personal data. Both are gitignored; keep it that way.
- Write scratch JSON (resume data, keywords) to `jobs/.work/`.

## Working on the code

- Read `.claude/CLAUDE.md` and the app guides (`apps/backend/CLAUDE.md`, `apps/frontend/CLAUDE.md`). The original project's `docs/agent/` folder is not in this copy (it is gitignored upstream), so links to it are dead. The fact bank is documented in [docs/fact-bank.md](docs/fact-bank.md).
- Before committing, run:

  ```bash
  cd apps/backend && uv run ruff check app tests && uv run pytest
  ```

  ```bash
  cd apps/frontend && npm run lint && npm run typecheck && npm run test
  ```

  Format only the files you changed (`npx oxfmt <files>`, `uv run ruff format <files>`). Translation changes go in all seven `apps/frontend/messages/*.json` files (`python3 scripts/check_locale_parity.py`).
- **Open follow-ups for the fact bank:**
  - The batch queue (`execute_tailoring_pipeline`) does not use it.
  - Roles and projects only in the bank are never added.
  - Education, certifications, languages and awards are not in it.
  - The agent-mode picker ranks by keyword overlap only (see "Tailoring: what works").
  - Master skills come back verbatim, typos included.
- **Updating from the original project:** `git fetch origin`, then `git merge origin/main` into `feature/fact-bank`. Expect conflicts mostly in `apps/backend/app/routers/resumes.py` and `apps/frontend/app/(default)/tailor/page.tsx`; rerun all tests afterwards.

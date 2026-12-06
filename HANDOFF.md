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

As of 2026-12-06: **no master resume yet, the fact bank is empty, no jobs added.** The owner was about to send their current CV.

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

1. **Master resume.** Get the owner's current CV (PDF, DOCX or text). Run `extract_document_text`, build `resume_data` faithfully (copy, don't improve), `create_master_resume`, then ask them to check it at `http://localhost:3000/resumes/<id>`.
2. **Fact bank.** For each older or alternative CV: extract it the same way, then `add_to_fact_bank resume_data:=@… source="<file name>"`. Keep company names the same as in the master, or the roles won't match. The owner can review it at <http://localhost:3000/fact-bank>.
3. **Tailor per job.** The job is pasted in chat or saved in `jobs/`. `add_job` with keywords → `get_fact_bank_source` → write the tailored resume → `tailor_and_verify … use_fact_bank:=true` → fix issues and run two writing rounds → give the owner the summary table (see the skill).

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
- **Open follow-ups for the fact bank:** the batch queue (`execute_tailoring_pipeline`) does not use it; roles and projects only in the bank are never added; education, certifications, languages and awards are not in it.
- **Updating from the original project:** `git fetch origin`, then `git merge origin/main` into `feature/fact-bank`. Expect conflicts mostly in `apps/backend/app/routers/resumes.py` and `apps/frontend/app/(default)/tailor/page.tsx`; rerun all tests afterwards.

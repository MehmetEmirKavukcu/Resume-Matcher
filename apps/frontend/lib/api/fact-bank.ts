import { apiFetch, apiPost, apiPut, parseErrorDetail } from './client';

/** One way of presenting a role: a title and its bullets (usually one per resume). */
export interface FactVersion {
  id: string;
  title: string;
  bullets: string[];
  /** Where it came from: a resume title, a file name, or empty for manual entries. */
  source: string;
}

/** A role at one employer, with every version of it. */
export interface FactExperience {
  id: string;
  company: string;
  location: string;
  years: string;
  versions: FactVersion[];
}

export interface FactProject {
  id: string;
  name: string;
  role: string;
  years: string;
  bullets: string[];
}

export interface FactBank {
  experiences: FactExperience[];
  projects: FactProject[];
  skills: string[];
}

export interface FactBankState {
  fact_bank: FactBank;
  /** Default for tailoring when a request does not choose (the queue, agent tools). */
  enabled: boolean;
  updated_at: string | null;
}

export interface FactBankMergeSummary {
  experiences_added: number;
  versions_added: number;
  bullets_added: number;
  projects_added: number;
  skills_added: number;
}

export interface FactBankImportResult extends FactBankState {
  summary: FactBankMergeSummary;
}

/** How a tailoring run used the fact bank (null on the preview when it did not). */
export interface FactBankUsage {
  entries_matched: number;
  titles_changed: { company: string; from_title: string; to_title: string }[];
  bullets_offered: number;
  bullets_used: number;
  skills_added: string[];
}

export const EMPTY_FACT_BANK: FactBank = { experiences: [], projects: [], skills: [] };

export function newFactId(): string {
  return Math.random().toString(36).slice(2, 14);
}

export function isFactBankEmpty(bank: FactBank): boolean {
  return bank.experiences.length === 0 && bank.projects.length === 0 && bank.skills.length === 0;
}

export function countFactBank(bank: FactBank): {
  experiences: number;
  versions: number;
  bullets: number;
  projects: number;
  skills: number;
} {
  const versions = bank.experiences.flatMap((e) => e.versions);
  return {
    experiences: bank.experiences.length,
    versions: versions.length,
    bullets:
      versions.reduce((n, v) => n + v.bullets.length, 0) +
      bank.projects.reduce((n, p) => n + p.bullets.length, 0),
    projects: bank.projects.length,
    skills: bank.skills.length,
  };
}

async function readJson<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    const detail = parseErrorDetail(await res.text().catch(() => ''));
    throw new Error(detail ?? fallback);
  }
  return (await res.json()) as T;
}

export async function fetchFactBank(): Promise<FactBankState> {
  return readJson(await apiFetch('/fact-bank'), 'Failed to load the fact bank');
}

export async function saveFactBank(bank: FactBank, enabled: boolean): Promise<FactBankState> {
  return readJson(
    await apiPut('/fact-bank', { fact_bank: bank, enabled }),
    'Failed to save the fact bank'
  );
}

export async function importResumeIntoFactBank(resumeId: string): Promise<FactBankImportResult> {
  return readJson(
    await apiPost(`/fact-bank/import-resume/${encodeURIComponent(resumeId)}`, {}),
    'Failed to add the resume'
  );
}

export async function importFileIntoFactBank(file: File): Promise<FactBankImportResult> {
  const form = new FormData();
  form.append('file', file);
  return readJson(
    await apiFetch('/fact-bank/import-file', { method: 'POST', body: form }),
    'Failed to add the file'
  );
}

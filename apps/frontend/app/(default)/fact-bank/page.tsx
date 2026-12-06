'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Plus, SpinnerGap, Trash, UploadSimple } from '@phosphor-icons/react';
import {
  countFactBank,
  EMPTY_FACT_BANK,
  fetchFactBank,
  importFileIntoFactBank,
  importResumeIntoFactBank,
  newFactId,
  saveFactBank,
  type FactBank,
  type FactBankImportResult,
  type FactBankMergeSummary,
  type FactExperience,
  type FactProject,
  type FactVersion,
} from '@/lib/api/fact-bank';
import { fetchResumeList, type ResumeListItem } from '@/lib/api/resume';
import { useStatusCache } from '@/lib/context/status-cache';
import { useTranslations } from '@/lib/i18n';
import { cn } from '@/lib/utils';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Dropdown } from '@/components/ui/dropdown';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { Label, labelClass } from '@/components/ui/label';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { PanelHeader } from '@/components/ui/panel-header';
import { StatusIndicator } from '@/components/ui/status-indicator';
import { Textarea } from '@/components/ui/textarea';
import { ToggleSwitch } from '@/components/ui/toggle-switch';
import { toast } from '@/components/ui/toaster';

type Translate = (key: string, params?: Record<string, string | number>) => string;

const ACCEPTED_FILES = '.pdf,.docx';

// Lines in a textarea <-> a list. split/join round-trips exactly, so blank
// lines survive while typing; the server drops them on save.
const toLines = (items: string[]) => items.join('\n');
const fromLines = (text: string) => text.split('\n');

const resumeLabel = (r: ResumeListItem) => r.title || r.filename || r.resume_id;

function newVersion(): FactVersion {
  return { id: newFactId(), title: '', bullets: [], source: '' };
}

function newExperience(): FactExperience {
  return { id: newFactId(), company: '', location: '', years: '', versions: [newVersion()] };
}

function newProject(): FactProject {
  return { id: newFactId(), name: '', role: '', years: '', bullets: [] };
}

export default function FactBankPage() {
  const { t } = useTranslations();
  const { status, isLoading: statusLoading } = useStatusCache();
  const agentMode = !statusLoading && Boolean(status?.agent_mode);
  // Reading a file needs a model; agent mode has none on the server.
  const llmReady = !statusLoading && Boolean(status?.llm_configured);

  const [bank, setBank] = useState<FactBank>(EMPTY_FACT_BANK);
  const [enabled, setEnabled] = useState(true);
  const [load, setLoad] = useState<'loading' | 'ready' | 'error'>('loading');
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [resumes, setResumes] = useState<ResumeListItem[]>([]);
  const [importResumeId, setImportResumeId] = useState('');
  const [importing, setImporting] = useState(false);
  const [importSummary, setImportSummary] = useState<FactBankMergeSummary | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const state = await fetchFactBank();
        if (cancelled) return;
        setBank(state.fact_bank);
        setEnabled(state.enabled);
        setLoad('ready');
      } catch (err) {
        console.error('Failed to load the fact bank', err);
        if (!cancelled) setLoad('error');
      }
    })();
    void (async () => {
      try {
        const list = await fetchResumeList(true);
        if (cancelled) return;
        const ready = list.filter((r) => r.processing_status === 'ready');
        setResumes(ready);
        setImportResumeId((current) => current || ready[0]?.resume_id || '');
      } catch (err) {
        console.error('Failed to load resumes', err);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Warn before leaving with unsaved edits.
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [dirty]);

  const edit = useCallback((change: (current: FactBank) => FactBank) => {
    setBank((current) => change(current));
    setDirty(true);
  }, []);

  const updateExperience = (id: string, change: (e: FactExperience) => FactExperience) =>
    edit((b) => ({
      ...b,
      experiences: b.experiences.map((e) => (e.id === id ? change(e) : e)),
    }));

  const updateVersion = (
    experienceId: string,
    versionId: string,
    change: (v: FactVersion) => FactVersion
  ) =>
    updateExperience(experienceId, (e) => ({
      ...e,
      versions: e.versions.map((v) => (v.id === versionId ? change(v) : v)),
    }));

  const updateProject = (id: string, change: (p: FactProject) => FactProject) =>
    edit((b) => ({ ...b, projects: b.projects.map((p) => (p.id === id ? change(p) : p)) }));

  const save = async (): Promise<boolean> => {
    setSaving(true);
    setError(null);
    try {
      const state = await saveFactBank(bank, enabled);
      setBank(state.fact_bank);
      setEnabled(state.enabled);
      setDirty(false);
      return true;
    } catch (err) {
      console.error('Failed to save the fact bank', err);
      setError(t('factBank.errors.saveFailed'));
      return false;
    } finally {
      setSaving(false);
    }
  };

  const handleSave = async () => {
    if (await save()) toast.success(t('factBank.saved'));
  };

  // Imports merge into the stored bank, so unsaved edits are saved first.
  const runImport = async (work: () => Promise<FactBankImportResult>) => {
    setImportSummary(null);
    setError(null);
    if (dirty && !(await save())) return;
    setImporting(true);
    try {
      const result = await work();
      setBank(result.fact_bank);
      setEnabled(result.enabled);
      setDirty(false);
      setImportSummary(result.summary);
    } catch (err) {
      console.error('Fact bank import failed', err);
      setError(t('factBank.errors.importFailed'));
    } finally {
      setImporting(false);
    }
  };

  const handleFile = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (file) void runImport(() => importFileIntoFactBank(file));
  };

  const counts = countFactBank(bank);
  const busy = saving || importing;

  return (
    <PageFrame width="narrow">
      <PageHeader>
        <PageHeader.Back href="/dashboard">{t('common.back')}</PageHeader.Back>
        <PageHeader.Title>{t('factBank.title')}</PageHeader.Title>
        <PageHeader.Subtitle>{t('factBank.subtitle')}</PageHeader.Subtitle>
      </PageHeader>

      <div className="space-y-8 px-8 py-8 md:px-12">
        <Alert tone="info">{t('factBank.explainer')}</Alert>

        {load === 'error' && <Alert tone="error">{t('factBank.errors.loadFailed')}</Alert>}
        {error && <Alert tone="error">{error}</Alert>}

        {load === 'loading' ? (
          <p className="flex items-center gap-2 font-mono text-sm text-steel">
            <SpinnerGap className="size-4 animate-spin" aria-hidden="true" />
            {t('common.loading')}
          </p>
        ) : (
          load === 'ready' && (
            <>
              <ToggleSwitch
                checked={enabled}
                onCheckedChange={(value) => {
                  setEnabled(value);
                  setDirty(true);
                }}
                label={t('factBank.enabledLabel')}
                description={t('factBank.enabledDescription')}
                disabled={busy}
              />

              {/* Add facts */}
              <section className="space-y-4">
                <PanelHeader tone="input" title={t('factBank.import.title')} />
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-3 border border-ink bg-white p-4 shadow-sw-nested">
                    <p className={labelClass}>{t('factBank.import.fromResume')}</p>
                    <p className="text-sm text-ink-soft">
                      {t('factBank.import.fromResumeDescription')}
                    </p>
                    {resumes.length > 0 ? (
                      <>
                        <Dropdown
                          options={resumes.map((r) => ({
                            id: r.resume_id,
                            label: resumeLabel(r),
                          }))}
                          value={importResumeId}
                          onChange={setImportResumeId}
                          label={t('factBank.import.selectResume')}
                          disabled={busy}
                        />
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busy || !importResumeId}
                          onClick={() =>
                            void runImport(() => importResumeIntoFactBank(importResumeId))
                          }
                        >
                          {t('factBank.import.importButton')}
                        </Button>
                      </>
                    ) : (
                      <p className="font-mono text-sm text-steel">
                        {t('factBank.import.noResumes')}
                      </p>
                    )}
                  </div>

                  <div className="space-y-3 border border-ink bg-white p-4 shadow-sw-nested">
                    <p className={labelClass}>{t('factBank.import.fromFile')}</p>
                    {agentMode ? (
                      <p className="text-sm text-ink-soft">{t('factBank.import.agentModeHint')}</p>
                    ) : !llmReady ? (
                      <p className="text-sm text-ink-soft">{t('factBank.import.needsProvider')}</p>
                    ) : (
                      <>
                        <p className="text-sm text-ink-soft">
                          {t('factBank.import.fromFileDescription')}
                        </p>
                        <input
                          ref={fileInput}
                          type="file"
                          accept={ACCEPTED_FILES}
                          className="sr-only"
                          aria-label={t('factBank.import.chooseFile')}
                          tabIndex={-1}
                          onChange={handleFile}
                        />
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busy}
                          onClick={() => fileInput.current?.click()}
                        >
                          <UploadSimple aria-hidden="true" />
                          {t('factBank.import.chooseFile')}
                        </Button>
                      </>
                    )}
                  </div>
                </div>
                {importing && (
                  <p className="flex items-center gap-2 font-mono text-sm text-steel">
                    <SpinnerGap className="size-4 animate-spin" aria-hidden="true" />
                    {t('factBank.import.working')}
                  </p>
                )}
                {importSummary && (
                  <Alert tone="success">
                    {t('factBank.import.added', {
                      experiences: importSummary.experiences_added,
                      versions: importSummary.versions_added,
                      bullets: importSummary.bullets_added,
                      projects: importSummary.projects_added,
                      skills: importSummary.skills_added,
                    })}
                  </Alert>
                )}
              </section>

              {/* Jobs */}
              <section className="space-y-4">
                <PanelHeader tone="output" title={t('factBank.experiences.title')}>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() =>
                      edit((b) => ({ ...b, experiences: [...b.experiences, newExperience()] }))
                    }
                  >
                    <Plus aria-hidden="true" />
                    {t('factBank.experiences.add')}
                  </Button>
                </PanelHeader>
                {bank.experiences.length === 0 ? (
                  <EmptyState variant="framed" title={t('factBank.experiences.empty')} />
                ) : (
                  <ul className="space-y-4">
                    {bank.experiences.map((exp) => (
                      <ExperienceCard
                        key={exp.id}
                        exp={exp}
                        disabled={busy}
                        t={t}
                        onChange={(change) => updateExperience(exp.id, change)}
                        onChangeVersion={(versionId, change) =>
                          updateVersion(exp.id, versionId, change)
                        }
                        onRemove={() =>
                          edit((b) => ({
                            ...b,
                            experiences: b.experiences.filter((e) => e.id !== exp.id),
                          }))
                        }
                      />
                    ))}
                  </ul>
                )}
              </section>

              {/* Projects */}
              <section className="space-y-4">
                <PanelHeader tone="output" title={t('factBank.projects.title')}>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() => edit((b) => ({ ...b, projects: [...b.projects, newProject()] }))}
                  >
                    <Plus aria-hidden="true" />
                    {t('factBank.projects.add')}
                  </Button>
                </PanelHeader>
                {bank.projects.length === 0 ? (
                  <EmptyState variant="framed" title={t('factBank.projects.empty')} />
                ) : (
                  <ul className="space-y-4">
                    {bank.projects.map((project) => (
                      <ProjectCard
                        key={project.id}
                        project={project}
                        disabled={busy}
                        t={t}
                        onChange={(change) => updateProject(project.id, change)}
                        onRemove={() =>
                          edit((b) => ({
                            ...b,
                            projects: b.projects.filter((p) => p.id !== project.id),
                          }))
                        }
                      />
                    ))}
                  </ul>
                )}
              </section>

              {/* Skills */}
              <section className="space-y-4">
                <PanelHeader tone="output" title={t('factBank.skills.title')} />
                <div className="space-y-2">
                  <Label htmlFor="fact-bank-skills">{t('factBank.skills.label')}</Label>
                  <p className="text-sm text-ink-soft">{t('factBank.skills.description')}</p>
                  <Textarea
                    id="fact-bank-skills"
                    rows={6}
                    value={toLines(bank.skills)}
                    disabled={busy}
                    onChange={(e) => edit((b) => ({ ...b, skills: fromLines(e.target.value) }))}
                  />
                </div>
              </section>

              {/* Save bar */}
              <div className="sticky bottom-0 z-10 -mx-8 flex flex-wrap items-center justify-between gap-4 border-t border-ink bg-canvas px-8 py-4 md:-mx-12 md:px-12">
                <span className="font-mono text-xs text-steel">
                  {t('factBank.summary', {
                    experiences: counts.experiences,
                    versions: counts.versions,
                    bullets: counts.bullets,
                    skills: counts.skills,
                  })}
                </span>
                <div className="flex items-center gap-4">
                  {dirty && (
                    <StatusIndicator tone="neutral">{t('factBank.unsaved')}</StatusIndicator>
                  )}
                  <Button onClick={() => void handleSave()} disabled={busy || !dirty}>
                    {saving && <SpinnerGap className="animate-spin" aria-hidden="true" />}
                    {saving ? t('factBank.saving') : t('factBank.save')}
                  </Button>
                </div>
              </div>
            </>
          )
        )}
      </div>
    </PageFrame>
  );
}

function ExperienceCard({
  exp,
  disabled,
  t,
  onChange,
  onChangeVersion,
  onRemove,
}: {
  exp: FactExperience;
  disabled: boolean;
  t: Translate;
  onChange: (change: (e: FactExperience) => FactExperience) => void;
  onChangeVersion: (versionId: string, change: (v: FactVersion) => FactVersion) => void;
  onRemove: () => void;
}) {
  const field = (name: string) => `exp-${exp.id}-${name}`;
  return (
    <li className="space-y-4 border border-ink bg-white p-4 shadow-sw-nested">
      <div className="flex items-start gap-3">
        <div className="grid flex-1 gap-3 sm:grid-cols-3">
          <div className="space-y-1">
            <Label htmlFor={field('company')}>{t('factBank.experiences.company')}</Label>
            <Input
              id={field('company')}
              value={exp.company}
              disabled={disabled}
              onChange={(e) => onChange((x) => ({ ...x, company: e.target.value }))}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor={field('years')}>{t('factBank.experiences.years')}</Label>
            <Input
              id={field('years')}
              value={exp.years}
              disabled={disabled}
              onChange={(e) => onChange((x) => ({ ...x, years: e.target.value }))}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor={field('location')}>{t('factBank.experiences.location')}</Label>
            <Input
              id={field('location')}
              value={exp.location}
              disabled={disabled}
              onChange={(e) => onChange((x) => ({ ...x, location: e.target.value }))}
            />
          </div>
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          disabled={disabled}
          onClick={onRemove}
          aria-label={t('factBank.experiences.remove')}
          title={t('factBank.experiences.remove')}
        >
          <Trash aria-hidden="true" />
        </Button>
      </div>

      <div className="space-y-4">
        <p className={labelClass}>{t('factBank.experiences.versionsLabel')}</p>
        {exp.versions.map((version, index) => (
          <div
            key={version.id}
            className={cn('space-y-2', index > 0 && 'border-t border-ink pt-4')}
          >
            <div className="flex items-end gap-3">
              <div className="flex-1 space-y-1">
                <Label htmlFor={field(`${version.id}-title`)}>
                  {t('factBank.experiences.versionTitle')}
                </Label>
                <Input
                  id={field(`${version.id}-title`)}
                  value={version.title}
                  disabled={disabled}
                  onChange={(e) =>
                    onChangeVersion(version.id, (v) => ({ ...v, title: e.target.value }))
                  }
                />
              </div>
              <Button
                variant="ghost"
                size="icon-sm"
                disabled={disabled}
                onClick={() =>
                  onChange((x) => ({
                    ...x,
                    versions: x.versions.filter((v) => v.id !== version.id),
                  }))
                }
                aria-label={t('factBank.experiences.removeVersion')}
                title={t('factBank.experiences.removeVersion')}
              >
                <Trash aria-hidden="true" />
              </Button>
            </div>
            {version.source && (
              <p className="font-mono text-xs text-steel">
                {t('factBank.experiences.versionSource', { source: version.source })}
              </p>
            )}
            <Label htmlFor={field(`${version.id}-bullets`)}>
              {t('factBank.experiences.bulletsLabel')}
            </Label>
            <Textarea
              id={field(`${version.id}-bullets`)}
              rows={Math.min(12, Math.max(3, version.bullets.length + 1))}
              value={toLines(version.bullets)}
              disabled={disabled}
              onChange={(e) =>
                onChangeVersion(version.id, (v) => ({ ...v, bullets: fromLines(e.target.value) }))
              }
            />
          </div>
        ))}
        <Button
          variant="outline"
          size="sm"
          disabled={disabled}
          onClick={() => onChange((x) => ({ ...x, versions: [...x.versions, newVersion()] }))}
        >
          <Plus aria-hidden="true" />
          {t('factBank.experiences.addVersion')}
        </Button>
      </div>
    </li>
  );
}

function ProjectCard({
  project,
  disabled,
  t,
  onChange,
  onRemove,
}: {
  project: FactProject;
  disabled: boolean;
  t: Translate;
  onChange: (change: (p: FactProject) => FactProject) => void;
  onRemove: () => void;
}) {
  const field = (name: string) => `project-${project.id}-${name}`;
  return (
    <li className="space-y-4 border border-ink bg-white p-4 shadow-sw-nested">
      <div className="flex items-start gap-3">
        <div className="grid flex-1 gap-3 sm:grid-cols-3">
          <div className="space-y-1">
            <Label htmlFor={field('name')}>{t('factBank.projects.name')}</Label>
            <Input
              id={field('name')}
              value={project.name}
              disabled={disabled}
              onChange={(e) => onChange((p) => ({ ...p, name: e.target.value }))}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor={field('role')}>{t('factBank.projects.role')}</Label>
            <Input
              id={field('role')}
              value={project.role}
              disabled={disabled}
              onChange={(e) => onChange((p) => ({ ...p, role: e.target.value }))}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor={field('years')}>{t('factBank.experiences.years')}</Label>
            <Input
              id={field('years')}
              value={project.years}
              disabled={disabled}
              onChange={(e) => onChange((p) => ({ ...p, years: e.target.value }))}
            />
          </div>
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          disabled={disabled}
          onClick={onRemove}
          aria-label={t('factBank.projects.remove')}
          title={t('factBank.projects.remove')}
        >
          <Trash aria-hidden="true" />
        </Button>
      </div>
      <div className="space-y-2">
        <Label htmlFor={field('bullets')}>{t('factBank.experiences.bulletsLabel')}</Label>
        <Textarea
          id={field('bullets')}
          rows={Math.min(12, Math.max(3, project.bullets.length + 1))}
          value={toLines(project.bullets)}
          disabled={disabled}
          onChange={(e) => onChange((p) => ({ ...p, bullets: fromLines(e.target.value) }))}
        />
      </div>
    </li>
  );
}

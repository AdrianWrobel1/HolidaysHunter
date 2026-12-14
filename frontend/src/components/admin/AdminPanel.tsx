'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Fragment, useState } from 'react';
import {
  AlertTriangle,
  ChevronDown,
  CircleCheck,
  CircleDashed,
  CircleSlash,
  CircleX,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  Send,
  Trash2,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import {
  type ActionResult,
  type AdminJob,
  type AdminOverview,
  type AdminProvider,
  type JobRun,
  type ProviderStatus,
  TIMELINE_LABELS,
  clearAdminLogs,
  fetchAdminLogs,
  fetchAdminOverview,
  formatBytes,
  formatDuration,
  importProviderNow,
  pauseJob,
  resumeJob,
  runJobNow,
  sendTelegramTest,
  setProviderEnabled,
} from '@/lib/admin';
import { formatAgo, providerLabel } from '@/lib/format';
import { cn } from '@/lib/utils';

const STATUS: Record<ProviderStatus | 'running' | 'skipped', { label: string; cls: string; Icon: typeof CircleCheck }> = {
  ok: { label: 'Działa', cls: 'text-emerald-700 dark:text-emerald-400', Icon: CircleCheck },
  warn: { label: 'Uwaga', cls: 'text-amber-600 dark:text-amber-400', Icon: AlertTriangle },
  error: { label: 'Błąd', cls: 'text-red-700 dark:text-red-400', Icon: CircleX },
  off: { label: 'Wyłączone', cls: 'text-muted-foreground', Icon: CircleSlash },
  unknown: { label: 'Brak danych', cls: 'text-muted-foreground', Icon: CircleDashed },
  running: { label: 'Trwa', cls: 'text-primary', Icon: Loader2 },
  skipped: { label: 'Pominięte', cls: 'text-muted-foreground', Icon: CircleSlash },
};

function StatusIcon({ status, withLabel = false }: { status: keyof typeof STATUS; withLabel?: boolean }) {
  const s = STATUS[status];
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-sm font-medium', s.cls)} title={s.label}>
      <s.Icon className={cn('size-4', status === 'running' && 'animate-spin')} aria-hidden="true" />
      {withLabel ? s.label : <span className="sr-only">{s.label}</span>}
    </span>
  );
}

/** „Import itaka” → „Import ITAKA” (nazwy biur jak w reszcie aplikacji). */
const jobName = (j: { id: string; name: string }) => (j.id.startsWith('import_') ? `Import ${providerLabel(j.id.slice(7))}` : j.name);
const ago = (iso: string | null | undefined) => (iso ? formatAgo(iso) : '–');
const num = (n: number | null | undefined) => (n == null ? '–' : n.toLocaleString('pl-PL'));
const time = (iso: string) => new Date(iso).toLocaleString('pl-PL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });

function Section({ id, title, description, actions, children }: { id: string; title: string; description?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section id={id} className="flex scroll-mt-6 flex-col gap-2">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-[13px] font-semibold uppercase tracking-wide text-muted-foreground">{title}</h2>
          {description && <p className="text-xs text-muted-foreground">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

function Box({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('overflow-hidden rounded-2xl border border-border bg-card', className)}>{children}</div>;
}

function Tile({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: 'warn' | 'error' }) {
  return (
    <div
      className={cn(
        'flex flex-col gap-0.5 rounded-2xl border border-border bg-card px-4 py-3',
        tone === 'warn' && 'border-amber-400/60',
        tone === 'error' && 'border-red-500/60',
      )}
    >
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="tabular text-xl font-bold">{value}</span>
      {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
    </div>
  );
}

/** Problemy do zauważenia od razu, w prostych słowach. */
function problems(d: AdminOverview): { tone: 'warn' | 'error'; text: string }[] {
  const out: { tone: 'warn' | 'error'; text: string }[] = [];
  if (!d.config.scheduler_enabled) out.push({ tone: 'error', text: 'Harmonogram jest wyłączony (SCHEDULER_ENABLED=false), nic nie importuje się samo.' });
  if (d.config.import_paused) out.push({ tone: 'warn', text: 'Import automatyczny jest wstrzymany w Ustawieniach.' });
  for (const p of d.providers) {
    if (p.status === 'error') out.push({ tone: 'error', text: `${providerLabel(p.provider)}: ${p.status_reason}` });
  }
  if (!d.telegram.configured) out.push({ tone: 'warn', text: 'Telegram nie jest skonfigurowany, alerty nie dojdą na telefon.' });
  if (d.telegram.failed > 0 && (!d.telegram.last_sent_at || (d.telegram.last_error_at ?? '') > d.telegram.last_sent_at))
    out.push({ tone: 'warn', text: 'Ostatnia wiadomość na Telegram nie doszła.' });
  if (d.log_counts_24h.errors > 0) out.push({ tone: 'warn', text: `${d.log_counts_24h.errors} błędów w logach od doby (sekcja „Błędy”).` });
  return out;
}

export function AdminPanel() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['admin-overview'], queryFn: fetchAdminOverview, refetchInterval: 15_000 });
  const [message, setMessage] = useState<ActionResult | null>(null);
  const onDone = (r: ActionResult) => {
    setMessage(r);
    qc.invalidateQueries({ queryKey: ['admin-overview'] });
  };
  const onError = (e: Error) => setMessage({ ok: false, message: e.message });

  if (q.isPending) return <div className="h-64 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;
  if (!q.data)
    return (
      <p role="alert" className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
        Nie udało się wczytać panelu. Sprawdź, czy backend działa i jest zaktualizowany.
      </p>
    );
  const d = q.data;
  const okProviders = d.providers.filter((p) => p.status === 'ok').length;
  const badProviders = d.providers.filter((p) => p.status === 'error').length;
  const list = problems(d);

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          <Tile
            label="Biura"
            value={`${okProviders}/${d.providers.length}`}
            hint={
              badProviders
                ? `${badProviders} z błędem`
                : d.providers.some((p) => p.status === 'warn')
                  ? `${d.providers.filter((p) => p.status === 'warn').length} z uwagą`
                  : 'działa poprawnie'
            }
            tone={badProviders ? 'error' : okProviders < d.providers.filter((p) => p.enabled).length ? 'warn' : undefined}
          />
          <Tile label="Dostępne oferty" value={num(d.data.offers_available)} hint={`+${num(d.data.new_24h)} nowych w 24 h`} />
          <Tile label="Baza danych" value={formatBytes(d.database.size_bytes)} hint={`${num(d.data.offers_total)} ofert łącznie`} />
          <Tile label="Alerty" value={num(d.alerts.events_24h)} hint={`w 24 h, ${num(d.alerts.events_7d)} w 7 dni`} />
          <Tile
            label="Błędy w logach"
            value={num(d.log_counts_24h.errors)}
            hint={`${num(d.log_counts_24h.warnings)} ostrzeżeń w 24 h`}
            tone={d.log_counts_24h.errors ? 'warn' : undefined}
          />
          <Tile label="Działa od" value={formatDuration(d.system.uptime_s)} hint={d.import_running ? 'import trwa teraz…' : `pamięć ${d.system.memory_mb ?? '–'} MB`} />
        </div>
        {list.length > 0 && (
          <Box>
            <ul className="divide-y divide-border">
              {list.map((p, i) => (
                <li key={i} className="flex items-start gap-2 px-4 py-2.5 text-sm">
                  <StatusIcon status={p.tone === 'error' ? 'error' : 'warn'} />
                  {p.text}
                </li>
              ))}
            </ul>
          </Box>
        )}
        {message && (
          <p role="status" className={cn('rounded-xl px-3 py-2 text-sm', message.ok ? 'bg-deal text-deal-foreground' : 'bg-secondary text-foreground')}>
            {message.message}
          </p>
        )}
      </div>

      <ProvidersSection providers={d.providers} importRunning={d.import_running} onDone={onDone} onError={onError} />
      <JobsSection jobs={d.jobs} schedulerRunning={d.config.scheduler_running} onDone={onDone} onError={onError} />
      <RunsSection runs={d.runs} jobs={d.jobs} />
      <LogsSection />
      <div className="grid gap-8 lg:grid-cols-2 [&>*]:min-w-0">
        <DataSection d={d} />
        <div className="flex flex-col gap-8">
          <NotificationsSection d={d} onDone={onDone} onError={onError} />
          <ConfigSection d={d} />
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        Odświeża się co 15 sekund. Ostatnio {time(d.generated_at)}. Historia uruchomień przetrwa restart, logi i liczniki Telegrama liczą się od startu.
      </p>
    </div>
  );
}

type Handlers = { onDone: (r: ActionResult) => void; onError: (e: Error) => void };

function ProvidersSection({ providers, importRunning, onDone, onError }: { providers: AdminProvider[]; importRunning: boolean } & Handlers) {
  const qc = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const toggle = useMutation({
    mutationFn: ({ provider, enabled }: { provider: string; enabled: boolean }) => setProviderEnabled(provider, enabled),
    onSuccess: (r) => {
      onDone({ ok: true, message: `${providerLabel(r.provider)}: ${r.enabled ? 'włączone' : 'wyłączone z importu automatycznego'}.` });
      qc.invalidateQueries({ queryKey: ['admin-overview'] });
    },
    onError,
  });
  const run = useMutation({ mutationFn: (provider: string) => importProviderNow(provider), onSuccess: onDone, onError });

  return (
    <Section
      id="biura"
      title="Biura podróży"
      description="Stan importu każdego biura. Wyłączone biuro nie jest importowane automatycznie, ale jego oferty zostają."
    >
      <Box>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted-foreground">
              <tr className="border-b border-border">
                <th className="px-4 py-2 font-medium">Biuro</th>
                <th className="px-2 py-2 font-medium">Stan</th>
                <th className="hidden md:table-cell px-2 py-2 text-right font-medium">Dostępne</th>
                <th className="hidden md:table-cell px-2 py-2 text-right font-medium">Nowe 24 h</th>
                <th className="hidden md:table-cell px-2 py-2 font-medium">Ostatni udany import</th>
                <th className="px-2 py-2 font-medium">Import</th>
                <th className="px-4 py-2 text-right font-medium">Akcje</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {providers.map((p) => {
                const isOpen = open === p.provider;
                return (
                  <Fragment key={p.provider}>
                    <tr className="align-middle">
                      <td className="px-3 py-2.5 md:px-4">
                        <button
                          type="button"
                          onClick={() => setOpen(isOpen ? null : p.provider)}
                          className="inline-flex items-center gap-1 font-semibold hover:underline"
                          aria-expanded={isOpen}
                        >
                          <ChevronDown className={cn('size-4 transition-transform', !isOpen && '-rotate-90')} aria-hidden="true" />
                          {providerLabel(p.provider)}
                        </button>
                      </td>
                      <td className="px-2 py-2.5">
                        <div className="flex flex-col">
                          <StatusIcon status={p.status} withLabel />
                          <span className="text-xs text-muted-foreground">{p.status_reason}</span>
                          <span className="text-xs text-muted-foreground md:hidden">
                            {num(p.offers_available)} ofert · import {ago(p.last_ok_import_at ?? p.last_seen_at)}
                          </span>
                        </div>
                      </td>
                      <td className="hidden md:table-cell tabular px-2 py-2.5 text-right">{num(p.offers_available)}</td>
                      <td className="hidden md:table-cell tabular px-2 py-2.5 text-right">{num(p.new_24h)}</td>
                      <td className="hidden md:table-cell px-2 py-2.5 text-muted-foreground">{ago(p.last_ok_import_at ?? p.last_seen_at)}</td>
                      <td className="px-2 py-2.5">
                        <Switch
                          checked={p.enabled}
                          onCheckedChange={(enabled) => toggle.mutate({ provider: p.provider, enabled })}
                          disabled={toggle.isPending}
                          aria-label={`Import automatyczny: ${providerLabel(p.provider)}`}
                        />
                      </td>
                      <td className="px-3 py-2.5 text-right md:px-4">
                        <Button variant="outline" size="sm" onClick={() => run.mutate(p.provider)} disabled={run.isPending}>
                          <Play aria-hidden="true" />
                          <span className="sr-only sm:not-sr-only">{importRunning ? 'Do kolejki' : 'Importuj'}</span>
                        </Button>
                      </td>
                    </tr>
                    {isOpen && (
                      <tr>
                        <td colSpan={7} className="overflow-x-auto bg-secondary/50 px-4 py-3">
                          <ProviderImports provider={p} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Box>
    </Section>
  );
}

function ProviderImports({ provider }: { provider: AdminProvider }) {
  if (!provider.imports.length)
    return <p className="text-xs text-muted-foreground">Od uruchomienia nie było jeszcze importu tego biura.</p>;
  return (
    <table className="w-full text-xs">
      <thead className="text-left text-muted-foreground">
        <tr>
          <th className="py-1 pr-2 font-medium">Kraj</th>
          <th className="py-1 pr-2 font-medium">Wynik</th>
          <th className="py-1 pr-2 text-right font-medium">Pobrane</th>
          <th className="py-1 pr-2 text-right font-medium">Nowe</th>
          <th className="py-1 pr-2 text-right font-medium">Zmiana ceny</th>
          <th className="py-1 pr-2 text-right font-medium">Odrzucone</th>
          <th className="py-1 pr-2 font-medium">Kiedy</th>
          <th className="py-1 font-medium">Czas</th>
        </tr>
      </thead>
      <tbody>
        {provider.imports.map((r) => (
          <tr key={`${r.country}|${r.party ?? ''}`} className="align-top">
            <td className="py-1 pr-2">
              {r.country}
              {r.party && <span className="text-muted-foreground"> · {r.party}</span>}
            </td>
            <td className="py-1 pr-2">
              {r.ok ? (
                <StatusIcon status="ok" />
              ) : (
                <span className="flex flex-col gap-0.5">
                  <StatusIcon status="error" withLabel />
                  {r.consecutive_failures > 1 && <span className="text-muted-foreground">{r.consecutive_failures}× z rzędu</span>}
                  {r.error && <span className="max-w-md break-words font-mono text-[11px] text-muted-foreground">{r.error}</span>}
                </span>
              )}
            </td>
            <td className="tabular py-1 pr-2 text-right">{num(r.fetched)}</td>
            <td className="tabular py-1 pr-2 text-right">{num(r.new)}</td>
            <td className="tabular py-1 pr-2 text-right">{num(r.updated)}</td>
            <td className="tabular py-1 pr-2 text-right">{num(r.skipped)}</td>
            <td className="py-1 pr-2 text-muted-foreground">{ago(r.at)}</td>
            <td className="py-1 text-muted-foreground">{formatDuration(r.duration_s)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function runStatus(run: JobRun | null): keyof typeof STATUS {
  if (!run) return 'unknown';
  return run.status;
}

function JobsSection({ jobs, schedulerRunning, onDone, onError }: { jobs: AdminJob[]; schedulerRunning: boolean } & Handlers) {
  const action = useMutation({
    mutationFn: ({ id, kind }: { id: string; kind: 'run' | 'pause' | 'resume' }) =>
      kind === 'run' ? runJobNow(id) : kind === 'pause' ? pauseJob(id) : resumeJob(id),
    onSuccess: onDone,
    onError,
  });
  return (
    <Section
      id="zadania"
      title="Zadania w tle"
      description="Co aplikacja robi sama i kiedy. Wstrzymanie działa do restartu aplikacji; na stałe wstrzymasz import w Ustawieniach."
    >
      {!schedulerRunning && (
        <p className="rounded-xl bg-secondary px-3 py-2 text-sm">Harmonogram nie działa, więc zadania nie mają terminów i nie da się ich uruchomić stąd.</p>
      )}
      <Box>
        <ul className="divide-y divide-border">
          {jobs.map((j) => {
            const last = j.last_run;
            const scheduled = j.trigger !== 'jednorazowe';
            return (
              <li key={j.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
                <StatusIcon status={j.running ? 'running' : runStatus(last)} />
                <div className="flex min-w-0 flex-1 flex-col">
                  <span className="text-sm font-semibold">{jobName(j)}</span>
                  <span className="text-xs text-muted-foreground">{j.description}</span>
                  {last && (
                    <span className={cn('text-xs', last.status === 'error' ? 'text-red-700 dark:text-red-400' : 'text-muted-foreground')}>
                      Ostatnio {ago(last.finished_at ?? last.started_at)}
                      {last.duration_s != null && `, ${formatDuration(last.duration_s)}`}
                      {last.trigger === 'manual' && ', ręcznie'}
                      {last.summary && ` · ${last.summary}`}
                      {last.error && ` · ${last.error}`}
                    </span>
                  )}
                </div>
                <div className="flex flex-col items-end text-xs text-muted-foreground">
                  {j.paused ? <span className="font-medium text-amber-600 dark:text-amber-400">wstrzymane</span> : j.next_run_at ? <span>następne {ago(j.next_run_at)}</span> : <span>bez terminu</span>}
                </div>
                {scheduled && schedulerRunning && (
                  <div className="flex gap-2">
                    <Button variant="outline" size="sm" onClick={() => action.mutate({ id: j.id, kind: 'run' })} disabled={action.isPending || j.running}>
                      <Play aria-hidden="true" />
                      Uruchom
                    </Button>
                    {j.paused ? (
                      <Button variant="ghost" size="sm" onClick={() => action.mutate({ id: j.id, kind: 'resume' })} disabled={action.isPending}>
                        <Play aria-hidden="true" />
                        Wznów
                      </Button>
                    ) : (
                      <Button variant="ghost" size="sm" onClick={() => action.mutate({ id: j.id, kind: 'pause' })} disabled={action.isPending}>
                        <Pause aria-hidden="true" />
                        Wstrzymaj
                      </Button>
                    )}
                  </div>
                )}
              </li>
            );
          })}
          {jobs.length === 0 && <li className="px-4 py-3 text-sm text-muted-foreground">Brak zadań.</li>}
        </ul>
      </Box>
    </Section>
  );
}

function RunsSection({ runs, jobs }: { runs: JobRun[]; jobs: AdminJob[] }) {
  const [onlyErrors, setOnlyErrors] = useState(false);
  const names = Object.fromEntries(jobs.map((j) => [j.id, jobName(j)]));
  const shown = onlyErrors ? runs.filter((r) => r.status === 'error') : runs;
  return (
    <Section
      id="historia"
      title="Historia uruchomień"
      description="Ostatnie 40 uruchomień zadań w tle."
      actions={
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          <Switch checked={onlyErrors} onCheckedChange={setOnlyErrors} aria-label="Tylko nieudane" />
          Tylko nieudane
        </label>
      }
    >
      <Box>
        <div className="max-h-[420px] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-card text-left text-xs text-muted-foreground">
              <tr className="border-b border-border">
                <th className="px-4 py-2 font-medium">Kiedy</th>
                <th className="px-2 py-2 font-medium">Zadanie</th>
                <th className="px-2 py-2 font-medium">Wynik</th>
                <th className="px-2 py-2 font-medium">Czas</th>
                <th className="px-4 py-2 font-medium">Szczegóły</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {shown.map((r, i) => (
                <tr key={`${r.job_id}-${r.started_at}-${i}`} className="align-top">
                  <td className="whitespace-nowrap px-4 py-2 text-muted-foreground">{time(r.started_at)}</td>
                  <td className="px-2 py-2">
                    {names[r.job_id] ?? jobName({ id: r.job_id, name: r.job_id })}
                    {r.trigger === 'manual' && <span className="text-xs text-muted-foreground"> · ręcznie</span>}
                  </td>
                  <td className="px-2 py-2">
                    <StatusIcon status={r.status} withLabel />
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 text-muted-foreground">{formatDuration(r.duration_s)}</td>
                  <td className="px-4 py-2 text-xs text-muted-foreground">
                    {r.summary}
                    {r.error && <span className="block break-words font-mono text-red-700 dark:text-red-400">{r.error}</span>}
                  </td>
                </tr>
              ))}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-3 text-sm text-muted-foreground">
                    {onlyErrors ? 'Brak nieudanych uruchomień.' : 'Jeszcze nic się nie uruchomiło.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Box>
    </Section>
  );
}

function LogsSection() {
  const qc = useQueryClient();
  const [onlyErrors, setOnlyErrors] = useState(false);
  const logs = useQuery({ queryKey: ['admin-logs', onlyErrors], queryFn: () => fetchAdminLogs(onlyErrors ? 'ERROR' : undefined), refetchInterval: 30_000 });
  const clear = useMutation({
    mutationFn: clearAdminLogs,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin-logs'] });
      qc.invalidateQueries({ queryKey: ['admin-overview'] });
    },
  });
  return (
    <Section
      id="bledy"
      title="Błędy i ostrzeżenia"
      description="Ostatnie ostrzeżenia i błędy z logów backendu (od startu aplikacji)."
      actions={
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-xs text-muted-foreground">
            <Switch checked={onlyErrors} onCheckedChange={setOnlyErrors} aria-label="Tylko błędy" />
            Tylko błędy
          </label>
          <Button variant="ghost" size="sm" onClick={() => clear.mutate()} disabled={clear.isPending || !logs.data?.length}>
            <Trash2 aria-hidden="true" />
            Wyczyść
          </Button>
        </div>
      }
    >
      <Box>
        <div className="max-h-[420px] overflow-auto">
          {logs.data?.length ? (
            <ul className="divide-y divide-border">
              {logs.data.map((l, i) => (
                <li key={`${l.at}-${i}`} className="flex flex-col gap-0.5 px-4 py-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <StatusIcon status={l.level === 'WARNING' ? 'warn' : 'error'} />
                    <span className="text-muted-foreground">{time(l.at)}</span>
                    <span className="font-mono text-muted-foreground">{l.logger}</span>
                  </div>
                  <pre className="whitespace-pre-wrap break-words font-mono text-xs">{l.message}</pre>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-4 py-3 text-sm text-muted-foreground">{logs.isPending ? 'Wczytuję…' : 'Czysto, nic się nie dzieje.'}</p>
          )}
        </div>
      </Box>
    </Section>
  );
}

function DataSection({ d }: { d: AdminOverview }) {
  const maxTable = Math.max(1, ...d.database.tables.map((t) => t.size_bytes));
  return (
    <Section id="dane" title="Dane i baza" description="Ile jest danych i co zajmuje miejsce.">
      <Box>
        <dl className="grid grid-cols-2 gap-px bg-border text-sm">
          {[
            ['Oferty dostępne', num(d.data.offers_available)],
            ['Oferty niedostępne', num(d.data.offers_unavailable)],
            ['Niedostępne > 30 dni', num(d.data.gone_over_30d)],
            ['Widziane w 24 h', num(d.data.seen_24h)],
            ['Punkty historii cen', num(d.data.price_points)],
            ['Migracja bazy', d.database.migration ?? '–'],
          ].map(([label, value]) => (
            <div key={label} className="flex flex-col bg-card px-4 py-2.5">
              <dt className="text-xs text-muted-foreground">{label}</dt>
              <dd className="tabular font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
      </Box>
      <Box>
        <ul className="divide-y divide-border text-sm">
          {d.database.tables.map((t) => (
            <li key={t.name} className="flex items-center gap-3 px-4 py-2">
              <span className="w-28 truncate font-mono text-xs sm:w-44">{t.name}</span>
              <span className="relative h-2 flex-1 overflow-hidden rounded-full bg-secondary">
                <span className="absolute inset-y-0 left-0 rounded-full bg-primary/70" style={{ width: `${(t.size_bytes / maxTable) * 100}%` }} />
              </span>
              <span className="tabular w-20 text-right text-xs">{formatBytes(t.size_bytes)}</span>
              <span className="tabular hidden w-24 text-right text-xs text-muted-foreground sm:inline">{num(t.rows)} wierszy</span>
            </li>
          ))}
        </ul>
      </Box>
      <p className="text-xs text-muted-foreground">
        W pamięci backendu: {num(d.system.memory_caches.raw_payloads)} surowych odpowiedzi biur i {num(d.system.memory_caches.import_audit_records)} wpisów audytu
        importu (rosną do restartu).
      </p>
    </Section>
  );
}

function NotificationsSection({ d, onDone, onError }: { d: AdminOverview } & Handlers) {
  const test = useMutation({ mutationFn: sendTelegramTest, onSuccess: onDone, onError });
  const t = d.telegram;
  const timeline = Object.entries(d.alerts.timeline_7d);
  return (
    <Section id="powiadomienia" title="Powiadomienia">
      <Box>
        <ul className="divide-y divide-border text-sm">
          <li className="flex items-center justify-between gap-3 px-4 py-2.5">
            <div className="flex flex-col">
              <span className="flex items-center gap-2">
                <StatusIcon status={!t.configured ? 'off' : t.failed && (t.last_error_at ?? '') > (t.last_sent_at ?? '') ? 'warn' : 'ok'} />
                Telegram {t.bot_username ? `(@${t.bot_username})` : ''}
              </span>
              <span className="text-xs text-muted-foreground">
                {t.configured
                  ? `tryb ${t.mode}, od startu wysłane ${t.sent}, nieudane ${t.failed}${t.last_sent_at ? `, ostatnio ${ago(t.last_sent_at)}` : ''}`
                  : 'brak TELEGRAM_BOT_TOKEN lub TELEGRAM_CHAT_ID w backend/.env'}
              </span>
            </div>
            <Button variant="outline" size="sm" onClick={() => test.mutate()} disabled={test.isPending || !t.configured}>
              <Send aria-hidden="true" />
              Test
            </Button>
          </li>
          <li className="flex flex-col px-4 py-2.5">
            <span>
              Alerty: {num(d.alerts.events_24h)} w 24 h, {num(d.alerts.events_7d)} w 7 dni
            </span>
            <span className="text-xs text-muted-foreground">
              {d.alerts.last_event_at ? `ostatni ${ago(d.alerts.last_event_at)}` : 'jeszcze żadnego'}
              {timeline.length > 0 && ` · decyzje z 7 dni: ${timeline.map(([k, v]) => `${TIMELINE_LABELS[k] ?? k} ${v}`).join(', ')}`}
            </span>
          </li>
        </ul>
      </Box>
    </Section>
  );
}

function ConfigSection({ d }: { d: AdminOverview }) {
  const c = d.config;
  const rows: [string, string, boolean][] = [
    ['Logowanie', c.auth === 'password' ? 'hasło (APP_PASSWORD)' : c.auth === 'off' ? 'wyłączone' : 'brak hasła', c.auth !== 'none'],
    ['Import automatyczny', !c.scheduler_enabled ? 'wyłączony' : c.import_paused ? 'wstrzymany' : `co ${c.import_interval_minutes} min`, c.scheduler_enabled && !c.import_paused],
    ['Kraje', c.import_countries.join(', ') || '–', c.import_countries.length > 0],
    ['Lotniska wylotu', c.departure_cities.join(', ') || 'wszystkie', true],
    ['Asystent AI (Gemini)', c.gemini ? 'klucz ustawiony' : 'brak GEMINI_API_KEY', c.gemini],
    ['Loty (Travelpayouts)', c.flights ? 'włączone' : 'brak tokenu', c.flights],
    ['Link dla bliskich', c.public_app_url ? 'PUBLIC_APP_URL ustawiony' : 'brak PUBLIC_APP_URL', c.public_app_url],
  ];
  return (
    <Section id="konfiguracja" title="Konfiguracja" description="Ustawienia z backend/.env i Ustawień (bez wartości sekretów).">
      <Box>
        <ul className="divide-y divide-border text-sm">
          {rows.map(([label, value, good]) => (
            <li key={label} className="flex items-center justify-between gap-3 px-4 py-2">
              <span className="text-muted-foreground">{label}</span>
              <span className={cn('text-right', !good && 'text-amber-600 dark:text-amber-400')}>{value}</span>
            </li>
          ))}
          <li className="flex items-center justify-between gap-3 px-4 py-2 text-xs text-muted-foreground">
            <span>System</span>
            <span>
              Python {d.system.python}
              {d.system.version && ` · wersja ${d.system.version}`}
            </span>
          </li>
        </ul>
      </Box>
    </Section>
  );
}

export function AdminRefreshButton() {
  const qc = useQueryClient();
  const [spinning, setSpinning] = useState(false);
  return (
    <Button
      variant="outline"
      size="sm"
      onClick={async () => {
        setSpinning(true);
        await qc.invalidateQueries({ queryKey: ['admin-overview'] });
        await qc.invalidateQueries({ queryKey: ['admin-logs'] });
        setSpinning(false);
      }}
    >
      <RefreshCw className={spinning ? 'animate-spin' : undefined} aria-hidden="true" />
      Odśwież
    </Button>
  );
}

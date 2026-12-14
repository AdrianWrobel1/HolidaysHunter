// Panel administracyjny: co działa w tle, jak poszło i ręczne akcje.

import { getJson, sendJson } from './api';

export type ProviderStatus = 'ok' | 'warn' | 'error' | 'off' | 'unknown';
export type RunStatus = 'running' | 'ok' | 'error' | 'skipped';

export interface JobRun {
  job_id: string;
  started_at: string;
  finished_at: string | null;
  duration_s: number | null;
  status: RunStatus;
  trigger: 'scheduler' | 'manual';
  summary: string | null;
  error: string | null;
  details: Record<string, unknown>;
}

export interface ImportResult {
  provider: string;
  country: string;
  party: string | null;
  at: string;
  ok: boolean;
  fetched: number | null;
  new: number | null;
  updated: number | null;
  skipped: number | null;
  error: string | null;
  duration_s: number | null;
  last_ok_at: string | null;
  consecutive_failures: number;
}

export interface AdminProvider {
  provider: string;
  enabled: boolean;
  status: ProviderStatus;
  status_reason: string;
  offers_total: number;
  offers_available: number;
  new_24h: number;
  last_seen_at: string | null;
  last_ok_import_at: string | null;
  imports: ImportResult[];
}

export interface AdminJob {
  id: string;
  name: string;
  description: string;
  next_run_at: string | null;
  paused: boolean;
  trigger: string;
  running: boolean;
  last_run: JobRun | null;
}

export interface LogEntry {
  at: string;
  level: string;
  logger: string;
  message: string;
}

export interface AdminOverview {
  generated_at: string;
  system: {
    started_at: string;
    uptime_s: number;
    python: string;
    host: string;
    memory_mb: number | null;
    version: string | null;
    memory_caches: { raw_payloads: number; import_audit_records: number };
  };
  config: {
    auth: 'off' | 'password' | 'none';
    scheduler_enabled: boolean;
    scheduler_running: boolean;
    import_paused: boolean;
    import_interval_minutes: number;
    import_countries: string[];
    departure_cities: string[];
    telegram_mode: string;
    gemini: boolean;
    flights: boolean;
    public_app_url: boolean;
  };
  data: {
    offers_total: number;
    offers_available: number;
    offers_unavailable: number;
    new_24h: number;
    seen_24h: number;
    gone_over_30d: number;
    price_points: number;
  };
  database: {
    size_bytes: number | null;
    migration?: string | null;
    tables: { name: string; rows: number; size_bytes: number }[];
  };
  alerts: {
    events_24h: number;
    events_7d: number;
    last_event_at: string | null;
    timeline_7d: Record<string, number>;
  };
  telegram: {
    configured: boolean;
    enabled: boolean;
    mode: string;
    listener_running: boolean;
    bot_username: string | null;
    sent: number;
    failed: number;
    last_sent_at: string | null;
    last_error_at: string | null;
  };
  providers: AdminProvider[];
  import_running: boolean;
  jobs: AdminJob[];
  runs: JobRun[];
  log_counts_24h: { warnings: number; errors: number };
}

export interface ActionResult {
  ok: boolean;
  message: string;
}

export const fetchAdminOverview = () => getJson<AdminOverview>('/admin/overview');
export const fetchAdminLogs = (level?: 'ERROR') => getJson<LogEntry[]>(`/admin/logs${level ? `?level=${level}` : ''}`);
export const clearAdminLogs = () => sendJson<void>('DELETE', '/admin/logs');
export const runJobNow = (id: string) => sendJson<ActionResult>('POST', `/admin/jobs/${encodeURIComponent(id)}/run`);
export const pauseJob = (id: string) => sendJson<ActionResult>('POST', `/admin/jobs/${encodeURIComponent(id)}/pause`);
export const resumeJob = (id: string) => sendJson<ActionResult>('POST', `/admin/jobs/${encodeURIComponent(id)}/resume`);
export const importProviderNow = (provider: string, country?: string) =>
  sendJson<ActionResult>('POST', `/admin/providers/${provider}/import`, { country: country || null });
export const setProviderEnabled = (provider: string, enabled: boolean) =>
  sendJson<{ provider: string; enabled: boolean }>('PUT', `/admin/providers/${provider}/enabled`, { enabled });
export const sendTelegramTest = () => sendJson<ActionResult>('POST', '/admin/telegram/test');

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null) return '–';
  const units = ['B', 'KB', 'MB', 'GB'];
  let v = bytes;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v.toLocaleString('pl-PL', { maximumFractionDigits: v < 10 ? 1 : 0 })} ${units[i]}`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return '–';
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const m = Math.floor(seconds / 60);
  if (m < 60) return `${m} min ${Math.round(seconds % 60)} s`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h} h ${m % 60} min`;
  return `${Math.floor(h / 24)} dni ${h % 24} h`;
}

export const TIMELINE_LABELS: Record<string, string> = {
  sent: 'wysłane',
  suppressed_policy: 'pominięte (próg)',
  suppressed_cooldown: 'pominięte (przerwa)',
  suppressed_ignored: 'pominięte (ignorowane)',
  failed: 'nieudane',
};

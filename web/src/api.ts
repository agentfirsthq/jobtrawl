export type Remote = "fully_remote" | "hybrid" | "onsite" | "unknown";

export interface Job {
  id: string;
  title: string;
  company: string | null;
  url: string | null;
  source: string;
  location: string | null;
  country: string | null;
  remote_type: Remote;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  tags: string[];
  posted_at: string | null;
  first_seen_at: string | null;
  last_seen_at: string | null;
  closed_at: string | null;
  score: number | null;
  score_reason: string | null;
  ghost: string[];
  is_new: boolean;
}

export type JobDetail = Job & { description: string | null };

export interface Run {
  id: number;
  started_at: string;
  finished_at: string | null;
  new: number;
  seen: number;
}

export interface Facet {
  value: string;
  count: number;
}

export interface Stats {
  total_open: number;
  sources: number;
  last_run: Run | null;
  countries: Facet[];
  source_names: Facet[];
}

export type SourceStatus = "ok" | "empty" | "degraded" | "failing";

export interface SourceHealth {
  source: string;
  status: SourceStatus;
  last_count: number;
  typical_count: number;
  history: number[];
  last_error: string | null;
}

export interface Health {
  runs: Run[];
  sources: SourceHealth[];
}

export interface Diff {
  run: Run | null;
  new: Job[];
  gone: Job[];
}

export interface JobFilters {
  q: string;
  country: string;
  remote: string;
  source: string;
  days: string;
  hide_ghost: string;
  sort: string;
}

async function get<T>(path: string, params?: Record<string, string | number>): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) if (v !== "") qs.set(k, String(v));
  const res = await fetch(qs.size ? `${path}?${qs}` : path);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.error ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

export const api = {
  stats: () => get<Stats>("/api/stats"),
  jobs: (f: JobFilters, offset: number, limit = 50) =>
    get<{ total: number; jobs: Job[] }>("/api/jobs", { ...f, limit, offset }),
  job: (id: string) => get<JobDetail>(`/api/jobs/${encodeURIComponent(id)}`),
  health: () => get<Health>("/api/health"),
  diff: () => get<Diff>("/api/diff"),
};

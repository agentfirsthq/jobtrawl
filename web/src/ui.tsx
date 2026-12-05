import { useEffect, useState, type ReactNode } from "react";
import type { Job, Remote } from "./api";

export function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const on = () => setHash(location.hash);
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  const [path = "/", query = ""] = hash.replace(/^#/, "").split("?");
  return { path: path || "/", params: new URLSearchParams(query) };
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: true });
  useEffect(() => {
    let live = true;
    setState((s) => ({ data: s.data, loading: true }));
    fn().then(
      (data) => live && setState({ data, loading: false }),
      (e: Error) => live && setState({ error: e.message, loading: false }),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

export const GHOST_LABELS: Record<string, string> = {
  reposted: "Reposted",
  no_salary: "No salary",
  long_open: "Open 45d+",
  closed: "Closed",
};

export const REMOTE_LABELS: Record<Remote, string> = {
  fully_remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
  unknown: "",
};

const UNITS: [string, number][] = [
  ["y", 31536000],
  ["mo", 2592000],
  ["d", 86400],
  ["h", 3600],
  ["m", 60],
];

export function ago(iso: string | null): string {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  const [u, n] = UNITS.find(([, n]) => s >= n)!;
  return `${Math.floor(s / n)}${u} ago`;
}

export function fmtDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "—";
}

export function fmtTime(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";
}

export function salary(j: Job): string {
  const { salary_min: lo, salary_max: hi, salary_currency: cur } = j;
  if (lo == null && hi == null) return "";
  const f = (n: number) => new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n);
  const range = lo != null && hi != null && lo !== hi ? `${f(lo)}–${f(hi)}` : f((lo ?? hi)!);
  return `${cur ?? ""} ${range}`.trim();
}

export const metaLine = (j: Job) =>
  [j.company, j.location, j.country].filter(Boolean).join(" · ");

export function Byline({ job }: { job: Job }) {
  const place = [job.location, job.country].filter(Boolean).join(" · ");
  return (
    <div className="byline">
      {job.company && <span className="company">{job.company}</span>}
      {place && <span className="place">{place}</span>}
      <span className="src">{job.source}</span>
    </div>
  );
}

export function Chips({ job }: { job: Job }) {
  return (
    <div className="chips">
      {job.remote_type !== "unknown" && <span className="badge">{REMOTE_LABELS[job.remote_type]}</span>}
      {job.ghost.map((g) => (
        <span key={g} className="badge warn">
          {GHOST_LABELS[g] ?? g}
        </span>
      ))}
      {job.score != null && <span className="badge score">Score {job.score}</span>}
    </div>
  );
}

export function NewBadge() {
  return <span className="badge accent">NEW</span>;
}

export function Loading({ rows = 5 }: { rows?: number }) {
  return (
    <div className="panel" aria-busy="true">
      {Array.from({ length: rows }, (_, i) => (
        <div className="row skeleton" key={i}>
          <div className="sk w60" />
          <div className="sk w40" />
        </div>
      ))}
    </div>
  );
}

export function Notice({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="panel notice">
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

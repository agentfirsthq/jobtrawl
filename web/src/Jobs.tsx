import { useCallback, useEffect, useState } from "react";
import { api, type Job, type JobFilters, type Stats } from "./api";
import { ago, Byline, Chips, Loading, NewBadge, Notice, salary } from "./ui";

const PAGE = 50;
const KEYS = ["q", "country", "remote", "source", "days", "hide_ghost", "sort"] as const;

export function JobRow({ job }: { job: Job }) {
  const pay = salary(job);
  return (
    <li className="row">
      <div className="row-main">
        <div className="row-title">
          <a href={`#/job/${encodeURIComponent(job.id)}`}>{job.title}</a>
          {job.is_new && <NewBadge />}
        </div>
        <Byline job={job} />
        <Chips job={job} />
      </div>
      <div className="row-side">
        {pay && <div className="salary">{pay}</div>}
        <div className="meta">{ago(job.posted_at ?? job.first_seen_at)}</div>
      </div>
    </li>
  );
}

function Select(props: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: [string, string][];
}) {
  return (
    <label className="field">
      <span>{props.label}</span>
      <select value={props.value} onChange={(e) => props.onChange(e.target.value)}>
        <option value="">Any</option>
        {props.options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Jobs({ stats, params }: { stats?: Stats; params: URLSearchParams }) {
  const f = Object.fromEntries(KEYS.map((k) => [k, params.get(k) ?? ""])) as unknown as JobFilters;
  if (!f.sort) f.sort = "new";
  const key = JSON.stringify(f);

  const set = useCallback(
    (patch: Partial<JobFilters>) => {
      const next = new URLSearchParams();
      for (const [k, v] of Object.entries({ ...f, ...patch })) if (v && !(k === "sort" && v === "new")) next.set(k, v);
      location.replace(`#/${next.size ? "?" + next : ""}`);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key],
  );

  const [q, setQ] = useState(f.q);
  useEffect(() => setQ(f.q), [f.q]);
  useEffect(() => {
    if (q === f.q) return;
    const t = setTimeout(() => set({ q }), 300);
    return () => clearTimeout(t);
  }, [q, f.q, set]);

  const [jobs, setJobs] = useState<Job[]>([]);
  const [total, setTotal] = useState(0);
  const [busy, setBusy] = useState(true);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<string>();
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let live = true;
    setBusy(true);
    setError(undefined);
    api.jobs(f, 0, PAGE).then(
      (r) => live && (setJobs(r.jobs), setTotal(r.total), setBusy(false)),
      (e: Error) => live && (setError(e.message), setBusy(false)),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, retry]);

  const loadMore = () => {
    setMore(true);
    api.jobs(f, jobs.length, PAGE).then(
      (r) => (setJobs((j) => [...j, ...r.jobs]), setTotal(r.total), setMore(false)),
      (e: Error) => (setError(e.message), setMore(false)),
    );
  };

  const dirty = KEYS.some((k) => k !== "sort" && f[k]);

  return (
    <>
      <section className="filters" aria-label="Filters">
        <label className="field grow">
          <span>Search</span>
          <input type="search" placeholder="Title, company, tag" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <Select label="Country" value={f.country} onChange={(country) => set({ country })}
          options={(stats?.countries ?? []).map((c) => [c.value, `${c.value} (${c.count})`])} />
        <Select label="Remote" value={f.remote} onChange={(remote) => set({ remote })}
          options={[["fully_remote", "Fully remote"], ["hybrid", "Hybrid"], ["onsite", "On-site"]]} />
        <Select label="Source" value={f.source} onChange={(source) => set({ source })}
          options={(stats?.source_names ?? []).map((s) => [s.value, `${s.value} (${s.count})`])} />
        <Select label="Posted within" value={f.days} onChange={(days) => set({ days })}
          options={[["1", "1 day"], ["3", "3 days"], ["7", "7 days"], ["30", "30 days"]]} />
        <label className="field">
          <span>Sort</span>
          <select value={f.sort} onChange={(e) => set({ sort: e.target.value })}>
            <option value="new">Newest</option>
            <option value="score">Score</option>
          </select>
        </label>
        <label className="check">
          <input type="checkbox" checked={f.hide_ghost === "1"} onChange={(e) => set({ hide_ghost: e.target.checked ? "1" : "" })} />
          Hide ghost signals
        </label>
      </section>

      <div className="count meta">
        {busy ? "Loading…" : error ? "" : `${total.toLocaleString()} ${total === 1 ? "job" : "jobs"}`}
        {dirty && (
          <a href="#/" className="link">
            Clear filters
          </a>
        )}
      </div>

      {busy && !jobs.length ? (
        <Loading />
      ) : error && !jobs.length ? (
        <Notice
          title="Could not load jobs"
          action={<button className="btn glass" onClick={() => setRetry((n) => n + 1)}>Try again</button>}
        >
          {error}
        </Notice>
      ) : !jobs.length ? (
        <Notice title="No jobs match" action={dirty ? <a className="btn glass" href="#/">Clear filters</a> : undefined}>
          Loosen a filter or widen the date window.
        </Notice>
      ) : (
        <>
          <ul className={busy ? "panel list dim" : "panel list"}>
            {jobs.map((j) => (
              <JobRow key={j.id} job={j} />
            ))}
          </ul>
          {error && <p className="err">{error}</p>}
          {jobs.length < total && (
            <div className="more">
              <button className="btn glass" disabled={more} onClick={loadMore}>
                {more ? "Loading…" : `Load more (${total - jobs.length} left)`}
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}

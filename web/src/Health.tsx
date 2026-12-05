import { api, type Job, type Run, type SourceHealth } from "./api";
import { ago, fmtTime, Loading, metaLine, Notice, useAsync } from "./ui";

const ROWS = 6;

const latestRun = (runs: Run[]) => runs.reduce<Run | undefined>((a, r) => (!a || r.id > a.id ? r : a), undefined);

function Bars({ s }: { s: SourceHealth }) {
  const h = s.history.slice(-10);
  const max = Math.max(1, ...h, s.typical_count);
  return (
    <div className="bars" role="img" aria-label={`Last ${h.length} run counts: ${h.join(", ")}`}>
      {h.map((n, i) => {
        const latest = i === h.length - 1;
        const lit = Math.max(latest ? 1 : 0, Math.round((n / max) * ROWS));
        return (
          <div className="col" key={i} title={String(n)}>
            {Array.from({ length: ROWS }, (_, b) => (
              <i key={b} className={b < lit ? (latest ? "on" : "off") : ""} />
            ))}
          </div>
        );
      })}
    </div>
  );
}

function DiffList({ title, jobs, linked }: { title: string; jobs: Job[]; linked: boolean }) {
  const shown = jobs.slice(0, 12);
  return (
    <div className="diff-col">
      <h3>
        {title} <span className="peach">{jobs.length}</span>
      </h3>
      {jobs.length === 0 && <p className="meta">None</p>}
      <ul>
        {shown.map((j) => (
          <li key={j.id}>
            {linked ? <a href={`#/job/${encodeURIComponent(j.id)}`}>{j.title}</a> : <span>{j.title}</span>}
            <div className="meta">{metaLine(j) || j.source}</div>
          </li>
        ))}
      </ul>
      {jobs.length > shown.length && <p className="meta">+{jobs.length - shown.length} more</p>}
    </div>
  );
}

export function Health() {
  const health = useAsync(api.health, []);
  const diff = useAsync(api.diff, []);

  return (
    <>
      <h2 className="section">Last run</h2>
      {diff.loading && !diff.data ? (
        <Loading rows={2} />
      ) : diff.error || !diff.data ? (
        <Notice title="Could not load the last run">{diff.error}</Notice>
      ) : !diff.data.run ? (
        <Notice title="No runs yet">Run the collector once to see what changed.</Notice>
      ) : (
        <div className="panel diff">
          <div className="meta diff-head">
            Run #{diff.data.run.id} · {fmtTime(diff.data.run.started_at)} · {diff.data.run.seen.toLocaleString()} seen
          </div>
          <div className="diff-grid">
            <DiffList title="New" jobs={diff.data.new} linked />
            <DiffList title="Gone" jobs={diff.data.gone} linked />
          </div>
        </div>
      )}

      <h2 className="section">Sources</h2>
      {health.loading && !health.data ? (
        <Loading />
      ) : health.error || !health.data ? (
        <Notice title="Could not load source health">{health.error}</Notice>
      ) : health.data.sources.length === 0 ? (
        <Notice title="No sources yet">Nothing has run.</Notice>
      ) : (
        <div className="panel">
          <ul className="list">
            {health.data.sources.map((s) => (
              <li className="row health" key={s.source}>
                <div className="h-name">
                  <div className="row-title">
                    {s.source} <span className={`badge st-${s.status}`}>{s.status}</span>
                  </div>
                  <div className="meta">typical {s.typical_count} · {s.history.length} runs</div>
                </div>
                <Bars s={s} />
                <div className="big">{s.last_count.toLocaleString()}</div>
                {s.last_error && <div className="h-err">{s.last_error}</div>}
              </li>
            ))}
          </ul>
          {latestRun(health.data.runs) && (
            <div className="legend meta">
              <span><i className="sq off" /> earlier runs</span>
              <span><i className="sq on" /> latest run</span>
              <span>last run {ago(latestRun(health.data.runs)!.started_at)}</span>
            </div>
          )}
        </div>
      )}
    </>
  );
}

import { api } from "./api";
import { Byline, Chips, fmtDate, Loading, NewBadge, Notice, salary, useAsync } from "./ui";

export function Detail({ id }: { id: string }) {
  const { data: j, error, loading } = useAsync(() => api.job(id), [id]);

  if (loading && !j) return <Loading rows={3} />;
  if (error || !j)
    return (
      <Notice title="Job not found" action={<a className="btn glass" href="#/">Back</a>}>
        {error}
      </Notice>
    );

  const pay = salary(j);
  const dates: [string, string | null][] = [
    ["Posted", j.posted_at],
    ["First seen", j.first_seen_at],
    ["Last seen", j.last_seen_at],
    ["Closed", j.closed_at],
  ];

  return (
    <article className="panel detail">
      <div className="detail-head">
        <div>
          <h2>
            {j.title} {j.is_new && <NewBadge />}
          </h2>
          <Byline job={j} />
          <Chips job={j} />
        </div>
        <div className="detail-actions">
          {j.url && (
            <a className="btn primary" href={j.url} target="_blank" rel="noreferrer noopener">
              Open posting ↗
            </a>
          )}
          <button className="btn glass" onClick={() => (history.length > 1 ? history.back() : (location.hash = "#/"))}>
            Back
          </button>
        </div>
      </div>

      <dl className="facts">
        {pay && (
          <div>
            <dt>Salary</dt>
            <dd className="peach">{pay}</dd>
          </div>
        )}
        {dates.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{fmtDate(v)}</dd>
          </div>
        ))}
      </dl>

      {j.score != null && (
        <section className="block">
          <h3>Score {j.score}</h3>
          {j.score_reason && <p>{j.score_reason}</p>}
        </section>
      )}

      {j.tags.length > 0 && (
        <div className="chips">
          {j.tags.map((t) => (
            <span key={t} className="badge">
              {t}
            </span>
          ))}
        </div>
      )}

      <section className="block">
        <h3>Description</h3>
        {j.description ? <div className="desc">{j.description}</div> : <p className="meta">No description captured.</p>}
      </section>
    </article>
  );
}

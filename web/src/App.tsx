import type { ReactNode } from "react";
import { api } from "./api";
import { Detail } from "./Detail";
import { Health } from "./Health";
import { Jobs } from "./Jobs";
import { fmtTime, useAsync, useHash } from "./ui";

export interface HeroProps {
  eyebrow: string;
  title: ReactNode;
  sub?: ReactNode;
  actions?: ReactNode;
  compact?: boolean;
}

function Hero({ eyebrow, title, sub, actions, compact }: HeroProps) {
  return (
    <header className={compact ? "hero compact" : "hero"}>
      <div className="glow" aria-hidden />
      <div className="eyebrow">{eyebrow}</div>
      <h1>{title}</h1>
      {sub && <p className="sub">{sub}</p>}
      {actions && <div className="actions">{actions}</div>}
    </header>
  );
}

function Nav({ path }: { path: string }) {
  const link = (href: string, label: string, on: boolean) => (
    <a href={href} className={on ? "on" : ""}>
      {label}
    </a>
  );
  return (
    <nav className="nav">
      <a className="brand" href="#/">
        <span className="mark" />
        jobtrawl
      </a>
      <div className="nav-links">
        {link("#/", "Jobs", path === "/" || path.startsWith("/job/"))}
        {link("#/health", "Health", path === "/health")}
      </div>
      <a className="btn sm" href="/feed.xml">
        RSS
      </a>
    </nav>
  );
}

export function App() {
  const { path, params } = useHash();
  const stats = useAsync(api.stats, []);
  const s = stats.data;
  const run = s?.last_run;

  let hero: HeroProps;
  let page: ReactNode;
  if (path.startsWith("/job/")) {
    hero = { eyebrow: "JOB", title: "Posting details", compact: true };
    page = <Detail id={decodeURIComponent(path.slice(5))} />;
  } else if (path === "/health") {
    hero = {
      eyebrow: "SOURCE HEALTH",
      title: "Is every source still delivering?",
      sub: "Run counts per source, with the last error when one fails.",
      compact: true,
    };
    page = <Health />;
  } else {
    hero = {
      eyebrow: "JOBTRAWL",
      title: s ? `${s.total_open.toLocaleString()} open jobs from ${s.sources} sources` : "Open jobs, collected",
      sub: s ? (
        run ? (
          <>
            Last run {fmtTime(run.finished_at ?? run.started_at)} · <span className="peach">+{run.new} new</span>
          </>
        ) : (
          "No runs yet"
        )
      ) : stats.error ? (
        "Stats unavailable"
      ) : (
        "Loading…"
      ),
      actions: (
        <>
          <a className="btn primary" href="/feed.xml">
            RSS feed
          </a>
          <a className="btn glass" href="#/health">
            Source health
          </a>
        </>
      ),
    };
    page = <Jobs stats={s} params={params} />;
  }

  return (
    <>
      <Nav path={path} />
      <Hero {...hero} />
      <main className="main">{page}</main>
      <footer className="foot">jobtrawl · open-source job collection</footer>
    </>
  );
}

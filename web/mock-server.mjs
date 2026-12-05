// Zero-dependency mock of the jobtrawl API contract. Usage: node mock-server.mjs
import http from "node:http";

let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const pick = (a) => a[Math.floor(rnd() * a.length)];
const NOW = Date.now();
const DAY = 86400000;

const titles = ["Senior Backend Engineer", "Staff Platform Engineer", "Data Engineer", "Product Designer", "iOS Engineer", "ML Engineer", "Site Reliability Engineer", "Frontend Engineer", "Engineering Manager", "Security Engineer"];
const companies = ["Northwind", "Lumen Labs", "Orchard", "Tidepool", "Ferrous", "Kestrel", "Paperplane", "Quill", "Ambit", "Halcyon"];
const places = [["Berlin", "DE"], ["Stockholm", "SE"], ["London", "GB"], ["Amsterdam", "NL"], ["Lisbon", "PT"], ["Remote", null], ["Warsaw", "PL"]];
const sources = ["greenhouse", "lever", "ashby", "remoteok", "hn-whoishiring"];
const remotes = ["fully_remote", "hybrid", "onsite", "unknown"];
const ghosts = ["reposted", "no_salary", "long_open", "closed"];

const jobs = Array.from({ length: 137 }, (_, i) => {
  const [location, country] = pick(places);
  const posted = NOW - Math.floor(rnd() * 40) * DAY - Math.floor(rnd() * DAY);
  const paid = rnd() > 0.4;
  const min = 50000 + Math.floor(rnd() * 8) * 10000;
  const g = rnd() > 0.65 ? [pick(ghosts)] : [];
  if (!paid) g.push("no_salary");
  return {
    id: `job-${i + 1}`,
    title: pick(titles),
    company: i % 17 === 0 ? null : pick(companies),
    url: "https://example.com/jobs/" + (i + 1),
    source: pick(sources),
    location,
    country,
    remote_type: pick(remotes),
    salary_min: paid ? min : null,
    salary_max: paid ? min + 30000 : null,
    salary_currency: paid ? pick(["EUR", "USD", "GBP"]) : null,
    tags: ["python", "react", "kubernetes", "swift"].filter(() => rnd() > 0.6),
    posted_at: new Date(posted).toISOString(),
    first_seen_at: new Date(posted + 3600000).toISOString(),
    last_seen_at: new Date(NOW - 2 * 3600000).toISOString(),
    closed_at: g.includes("closed") ? new Date(NOW - DAY).toISOString() : null,
    score: rnd() > 0.5 ? Math.floor(40 + rnd() * 60) : null,
    score_reason: "Strong match on stack and seniority; salary band is above your floor.",
    ghost: [...new Set(g)],
    is_new: NOW - posted < 2 * DAY,
    description:
      "About the role\nWe are looking for an engineer to join a small, senior team.\n\nWhat you will do\n- Own services end to end\n- Review code and mentor teammates\n- <b>Not bold</b>: HTML must render as plain text\n\nWhat we offer\nRemote-friendly, equity, 30 days of leave.",
  };
});

const run = { id: 42, started_at: new Date(NOW - 3 * 3600000).toISOString(), finished_at: new Date(NOW - 3 * 3600000 + 240000).toISOString(), new: 18, seen: 2143 };
const hist = (base, jitter) => Array.from({ length: 10 }, () => Math.max(0, Math.round(base + (rnd() - 0.5) * jitter)));
const health = {
  runs: [run, { ...run, id: 41, new: 9 }],
  sources: [
    { source: "greenhouse", status: "ok", last_count: 812, typical_count: 800, history: hist(800, 60), last_error: null },
    { source: "lever", status: "ok", last_count: 436, typical_count: 430, history: hist(430, 40), last_error: null },
    { source: "ashby", status: "degraded", last_count: 91, typical_count: 260, history: [255, 262, 258, 270, 261, 259, 250, 180, 120, 91], last_error: null },
    { source: "remoteok", status: "empty", last_count: 0, typical_count: 95, history: [90, 98, 94, 97, 92, 96, 99, 0, 0, 0], last_error: null },
    { source: "hn-whoishiring", status: "failing", last_count: 0, typical_count: 40, history: [38, 41, 40, 39, 0, 0], last_error: "HTTPError: 503 Service Unavailable for https://hacker-news.firebaseio.com/v0/item/41234.json" },
  ],
};

const count = (key) => {
  const m = new Map();
  for (const j of jobs) if (j[key]) m.set(j[key], (m.get(j[key]) ?? 0) + 1);
  return [...m].map(([value, count]) => ({ value, count })).sort((a, b) => b.count - a.count);
};

const send = (res, code, body, type = "application/json") => {
  res.writeHead(code, { "content-type": type });
  res.end(type === "application/json" ? JSON.stringify(body) : body);
};

http
  .createServer((req, res) => {
    const u = new URL(req.url, "http://x");
    const p = u.pathname;
    const g = (k) => u.searchParams.get(k) ?? "";

    if (p === "/api/stats")
      return send(res, 200, { total_open: jobs.length, sources: sources.length, last_run: run, countries: count("country"), source_names: count("source") });

    if (p === "/api/jobs") {
      const q = g("q").toLowerCase();
      let r = jobs.filter(
        (j) =>
          (!q || `${j.title} ${j.company} ${j.tags.join(" ")}`.toLowerCase().includes(q)) &&
          (!g("country") || j.country === g("country")) &&
          (!g("remote") || j.remote_type === g("remote")) &&
          (!g("source") || j.source === g("source")) &&
          (!g("days") || NOW - Date.parse(j.posted_at) <= Number(g("days")) * DAY) &&
          (g("hide_ghost") !== "1" || !j.ghost.length) &&
          (g("include_closed") === "1" || !j.closed_at),
      );
      r = r.sort(g("sort") === "score" ? (a, b) => (b.score ?? -1) - (a.score ?? -1) : (a, b) => Date.parse(b.posted_at) - Date.parse(a.posted_at));
      const limit = Number(g("limit") || 50), offset = Number(g("offset") || 0);
      const strip = ({ description, ...j }) => j;
      return setTimeout(() => send(res, 200, { total: r.length, jobs: r.slice(offset, offset + limit).map(strip) }), 120);
    }

    const m = p.match(/^\/api\/jobs\/(.+)$/);
    if (m) {
      const j = jobs.find((x) => x.id === decodeURIComponent(m[1]));
      return j ? send(res, 200, j) : send(res, 404, { error: "job not found" });
    }
    if (p === "/api/health") return send(res, 200, health);
    if (p === "/api/diff") return send(res, 200, { run, new: jobs.filter((j) => j.is_new).slice(0, 14), gone: jobs.filter((j) => j.closed_at).slice(0, 5) });
    if (p === "/feed.xml") return send(res, 200, '<?xml version="1.0"?><rss version="2.0"><channel><title>jobtrawl</title></channel></rss>', "application/rss+xml");
    send(res, 404, { error: "not found" });
  })
  .listen(8787, "127.0.0.1", () => console.log("mock api on http://127.0.0.1:8787"));

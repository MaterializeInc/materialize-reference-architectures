# Query offload with Materialize

A reference architecture for moving expensive reads off your primary database.
A project-tracking app loads a workspace page with a query that joins and
aggregates projects, tasks, and comments. Materialize keeps the result of that
query up to date with change data capture, and the app reads it from an index
instead of recomputing it on Postgres for every page load.

Read the full walkthrough in the docs:
[Query offload](https://materialize.com/docs/fundamentals/architecture-patterns/query-offload/).

## Run it

Requires Docker. From the repository root:

```bash
cd query-offload
docker compose up --build
```

Open the dashboard at <http://localhost:8080>. Postgres takes about 20 seconds
to load the sample data (1.5 million comments) before the dashboard starts.
Page loads start against Postgres.

![The dashboard: page-load latency and throughput, Postgres time spent on page loads, and Postgres write latency, before and after offloading](ui-screenshot.png)

## Try it

- **Offload the page.** Switch **Serve page loads from** to Materialize. The
  app runs the same SQL, `SELECT * FROM workspace_overview WHERE workspace_id
  = $1`, against a different connection. Page loads per second go up, latency
  goes down, and the time Postgres spends on page loads drops to zero.
- **Add users.** Raise **Concurrent users** while Postgres serves the page.
  Page-load latency and Postgres write latency climb together, because reads
  and writes share the same primary.
- **Check freshness.** **Comment and time it** writes a comment to Postgres
  and times how long until the comment count in Materialize includes it.
- **Query Materialize.** `psql postgres://materialize@localhost:6875/materialize`,
  then `EXPLAIN SELECT * FROM workspace_overview WHERE workspace_id = 1;`. The
  plan reads `Explained Query (fast path)`: an index lookup with no
  computation. The Materialize Console is at <http://localhost:6874>.

## How it works

```
app ──writes──► Postgres ──CDC──► Materialize (index on workspace_overview)
 ▲                                        │
 └──────────── page loads (same SQL) ◄────┘
```

| Path | What it does |
| --- | --- |
| `postgres/init.sql` | The primary database: workspaces, projects, tasks, comments, and the `workspace_overview` view the page reads. |
| `materialize/setup.sql` | Ingests Postgres on the `ingest` cluster, defines the same `workspace_overview` view, and indexes it on the `serving` cluster. |
| `app/app.py` | Page-load workers, a writer that adds comments and moves tasks in Postgres, and the dashboard API. |
| `app/static/index.html` | The dashboard. |

## Adapt it

Copy this prompt into your coding agent to offload queries from your own
database:

```text
Offload read queries from my primary database to Materialize. Fetch
https://materialize.com/docs/markdown-docs/fundamentals/architecture-patterns/query-offload/index.md
and follow it. Start by asking me which database I use and which queries put
the most load on it.
```

## Clean up

```bash
docker compose down -v
```
